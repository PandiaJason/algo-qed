"""Path-sensitive symbolic execution engine and Z3 encoder for ALGO(qed)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import z3

from algo_qed.counterexamples.model import Counterexample
from algo_qed.diagnostics.errors import ResourceLimitError, UnsupportedSyntaxError
from algo_qed.ir.expressions import (
    BinOp,
    BoolOp,
    Call,
    Compare,
    Const,
    DictLit,
    FieldAccess,
    IfExpr,
    Implies,
    Index,
    IRExpr,
    ListLit,
    MethodCall,
    Old,
    Quantifier,
    SetLit,
    Slice,
    TupleLit,
    UnaryOp,
    Var,
    collect_free_vars,
)
from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.statements import (
    AssertStmt,
    AssignStmt,
    AssumeStmt,
    AugAssignStmt,
    BreakStmt,
    ContinueStmt,
    ExprStmt,
    FieldAssignStmt,
    ForRangeStmt,
    FunctionIR,
    IfStmt,
    IndexAssignStmt,
    IRStmt,
    PassStmt,
    RaiseStmt,
    ReturnStmt,
    UnsupportedStmt,
    WhileStmt,
)
from algo_qed.ir.types import (
    BOOL_TYPE,
    FLOAT_TYPE,
    INT_TYPE,
    STR_TYPE,
    DictType,
    FloatType,
    IntType,
    IRType,
    ListType,
    OptionalType,
    SetType,
    TupleType,
)
from algo_qed.semantics.python_semantics import (
    PY_NONE_VAL,
    is_py_none,
    py_abs,
    py_bool_to_int,
    py_floor_div,
    py_index_in_bounds,
    py_max,
    py_min,
    py_mod,
    py_normalize_index,
    py_pow_const,
    py_to_bool,
)
from algo_qed.semantics.status import ObligationStatus, PropertyType, SolverStatus
from algo_qed.solvers.base import SolverBackend, SolverConfig
from algo_qed.symbolic.limits import SymbolicLimits
from algo_qed.symbolic.state import SymbolicState
from algo_qed.verification.obligations import ProofObligation


def _z3_sort_for_type(ir_type: IRType, float_mode: str = "real") -> z3.SortRef:
    if isinstance(ir_type, IntType):
        if ir_type.bit_width is not None:
            return z3.BitVecSort(ir_type.bit_width)
        return z3.IntSort()
    if ir_type == BOOL_TYPE:
        return z3.BoolSort()
    if isinstance(ir_type, FloatType) or ir_type == FLOAT_TYPE:
        if float_mode == "ieee754":
            return z3.Float32() if (isinstance(ir_type, FloatType) and ir_type.bit_width == 32) else z3.Float64()
        return z3.RealSort()
    if ir_type == STR_TYPE:
        return z3.StringSort()
    if isinstance(ir_type, ListType):
        return z3.SeqSort(_z3_sort_for_type(ir_type.element, float_mode))
    if isinstance(ir_type, SetType):
        return z3.ArraySort(_z3_sort_for_type(ir_type.element, float_mode), z3.BoolSort())
    if isinstance(ir_type, DictType):
        return z3.ArraySort(
            _z3_sort_for_type(ir_type.key, float_mode),
            _z3_sort_for_type(ir_type.value, float_mode),
        )
    if isinstance(ir_type, OptionalType):
        return _z3_sort_for_type(ir_type.inner, float_mode)
    # Default to arbitrary-precision integer for unannotated Python variables
    return z3.IntSort()


def _make_symbol(name: str, ir_type: IRType | None = None, float_mode: str = "real") -> Any:
    sort = _z3_sort_for_type(ir_type, float_mode) if ir_type is not None else z3.IntSort()
    return z3.Const(name, sort)


def _fresh_like(name: str, existing: Any) -> Any:
    if z3.is_expr(existing):
        return z3.Const(name, existing.sort())
    return z3.Int(name)


def _collect_assigned_targets(stmts: tuple[IRStmt, ...]) -> set[str]:
    targets: set[str] = set()
    for stmt in stmts:
        if isinstance(stmt, (AssignStmt, AugAssignStmt)):
            targets.add(stmt.target)
        elif isinstance(stmt, FieldAssignStmt):
            targets.add(f"{stmt.target_obj}.{stmt.field_name}")
        elif isinstance(stmt, IndexAssignStmt):
            targets.add(stmt.target_name)
        elif isinstance(stmt, IfStmt):
            targets |= _collect_assigned_targets(stmt.then_body)
            targets |= _collect_assigned_targets(stmt.else_body)
        elif isinstance(stmt, (WhileStmt, ForRangeStmt)):
            if isinstance(stmt, ForRangeStmt):
                targets.add(stmt.target)
            targets |= _collect_assigned_targets(stmt.body)
    return targets


@dataclass
class _SymDict:
    """Symbolic Python dictionary backed by Z3 value/presence arrays and exact size."""

    vals: Any  # z3.ArrayRef (K -> V)
    present: Any  # z3.ArrayRef (K -> Bool)
    size: Any  # z3.ArithRef (Int)
    key_sort: z3.SortRef
    val_sort: z3.SortRef
    is_empty_untyped: bool = False

    def sort(self) -> Any:
        return self.vals.sort()


class SymbolicEngine:
    """Path-sensitive symbolic execution engine generating and discharging VCs via Z3."""

    def __init__(
        self,
        solver: SolverBackend,
        limits: SymbolicLimits | None = None,
        known_functions: dict[str, FunctionIR] | None = None,
        export_smtlib: bool = False,
    ) -> None:
        self.solver = solver
        self.limits = limits or SymbolicLimits()
        self.known_functions = known_functions or {}
        self.export_smtlib = export_smtlib
        self.solver_config = SolverConfig(
            timeout_ms=self.limits.solver_timeout_ms,
            memory_limit_mb=self.limits.max_memory_mb,
        )
        self._obligation_seq = 0
        self.obligations: list[ProofObligation] = []
        self.is_bounded: bool = False
        self.has_termination_proof: bool = False
        self.has_loops: bool = False
        self.has_unsupported: bool = False
        self.input_symbols: dict[str, Any] = {}
        self.assumptions_text: list[str] = []
        self._current_func: FunctionIR | None = None
        self._depth: int = 0
        self._path_count: int = 0
        self._fresh_counter: int = 0
        self._obj_counter: int = 0

    def _next_id(self, prefix: str) -> str:
        self._obligation_seq += 1
        return f"{prefix}_{self._obligation_seq:03d}"

    def _store_mutable(self, state: SymbolicState, name: str, new_val: Any) -> None:
        """Update `name` and all local variables currently aliased to the same object ID."""
        oid = state.obj_ids.get(name)
        if oid is None:
            state.env[name] = new_val
            return
        for var_name, var_oid in list(state.obj_ids.items()):
            if var_oid == oid:
                state.env[var_name] = new_val

    def _is_mutable_val(self, val: Any) -> bool:
        return isinstance(val, _SymDict) or (z3.is_seq(val) and not z3.is_string(val))

    def _is_nested_mutable_seq(self, val: Any) -> bool:
        """True iff `val` is a mutable list whose elements are themselves mutable containers."""
        if not (z3.is_seq(val) and not z3.is_string(val)):
            return False
        basis = val.sort().basis()
        return (isinstance(basis, z3.SeqSortRef) and basis != z3.StringSort()) or isinstance(basis, z3.ArraySortRef)

    def _taint_alias_group(self, state: SymbolicState, name: str) -> None:
        """Bidirectionally taint `name` and all variables sharing its object ID as unknown (-1)."""
        oid = state.obj_ids.get(name)
        if oid is None or oid == -1:
            state.obj_ids[name] = -1
            return
        for var_name, var_oid in list(state.obj_ids.items()):
            if var_oid == oid:
                state.obj_ids[var_name] = -1

    def _taint_free_mutable_vars(self, state: SymbolicState, expr: IRExpr) -> None:
        """Taint every mutable variable referenced in `expr` (and its alias group) as unknown (-1)."""
        for var_name in collect_free_vars(expr):
            if var_name in state.env and self._is_mutable_val(state.env[var_name]):
                self._taint_alias_group(state, var_name)

    def _fresh(self, prefix: str) -> str:
        self._fresh_counter += 1
        return f"__qed_{prefix}_{self._fresh_counter}"

    def _record_obligation(
        self,
        prop_type: PropertyType,
        description: str,
        location: SourceLocation,
        status: ObligationStatus,
        reason: str | None = None,
        formula: str = "",
        smtlib: str = "",
        solver_status: SolverStatus | None = None,
        elapsed_ms: float = 0.0,
        counterexample: Counterexample | None = None,
        assumptions: list[str] | None = None,
    ) -> ProofObligation:
        ob = ProofObligation(
            id=self._next_id(prop_type.value[:8]),
            property_type=prop_type,
            description=description,
            location=location,
            assumptions=assumptions or list(self.assumptions_text),
            formula=formula,
            smtlib=smtlib,
            solver_status=solver_status,
            status=status,
            reason=reason,
            elapsed_ms=elapsed_ms,
            counterexample=counterexample,
        )
        self.obligations.append(ob)
        return ob

    def _check_implication(
        self,
        state: SymbolicState,
        goal: z3.BoolRef,
        prop_type: PropertyType,
        description: str,
        location: SourceLocation,
        violated_label: str,
        check_feasibility: bool = False,
    ) -> ProofObligation:
        """Verify (path_conditions => goal) by checking SAT of (path_conditions ∧ ¬goal)."""
        if check_feasibility:
            feas = self.solver.check_sat(
                state.path_conditions,
                config=self.solver_config,
                symbol_names=self.input_symbols,
            )
            if feas.status == SolverStatus.UNSAT:
                return self._record_obligation(
                    prop_type=prop_type,
                    description=description,
                    location=location,
                    status=ObligationStatus.PROVEN,
                    reason="Unreachable path",
                    formula=str(goal),
                    solver_status=SolverStatus.UNSAT,
                    elapsed_ms=feas.elapsed_ms,
                )

        query = [*state.path_conditions, z3.Not(goal)]
        res = self.solver.check_sat(
            query,
            config=self.solver_config,
            symbol_names=self.input_symbols,
            export_smtlib=self.export_smtlib,
        )

        if res.status == SolverStatus.UNSAT:
            return self._record_obligation(
                prop_type=prop_type,
                description=description,
                location=location,
                status=ObligationStatus.PROVEN,
                formula=str(goal),
                smtlib=res.smtlib,
                solver_status=SolverStatus.UNSAT,
                elapsed_ms=res.elapsed_ms,
            )

        if res.status == SolverStatus.SAT:
            cex = Counterexample(
                violated_contract=violated_label,
                inputs={k: v for k, v in res.model.items() if not k.startswith("__qed_")},
                location=location,
                path_conditions=[str(c) for c in state.path_conditions],
                trace=list(state.trace),
                confirmed=False,
                reproduction_status="ABSTRACT",
            )
            return self._record_obligation(
                prop_type=prop_type,
                description=description,
                location=location,
                status=ObligationStatus.DISPROVEN,
                reason=f"Counterexample violates: {violated_label}",
                formula=str(goal),
                smtlib=res.smtlib,
                solver_status=SolverStatus.SAT,
                elapsed_ms=res.elapsed_ms,
                counterexample=cex,
            )

        if res.status == SolverStatus.UNKNOWN:
            return self._record_obligation(
                prop_type=prop_type,
                description=description,
                location=location,
                status=ObligationStatus.INCONCLUSIVE,
                reason=f"Solver returned UNKNOWN ({res.reason_unknown or 'unspecified'})",
                formula=str(goal),
                smtlib=res.smtlib,
                solver_status=SolverStatus.UNKNOWN,
                elapsed_ms=res.elapsed_ms,
            )

        return self._record_obligation(
            prop_type=prop_type,
            description=description,
            location=location,
            status=ObligationStatus.ERROR,
            reason=res.error_message or "Solver error",
            formula=str(goal),
            smtlib=res.smtlib,
            solver_status=SolverStatus.ERROR,
            elapsed_ms=res.elapsed_ms,
        )

    def _is_path_feasible(self, conditions: list[z3.BoolRef]) -> bool:
        if not conditions:
            return True
        res = self.solver.check_sat(conditions, config=self.solver_config)
        # If UNKNOWN or ERROR, conservatively treat as feasible to preserve soundness
        return res.status != SolverStatus.UNSAT

    def _should_check_signed_overflow(self) -> bool:
        """True iff signed fixed-width overflow should emit a safety failure.

        Language-accurate defaults under overflow_mode="auto":
          - C++: signed overflow is Undefined Behaviour -> ALWAYS checked.
          - Go:  signed overflow is defined two's-complement wraparound -> NOT UB
                 (unless overflow_mode="strict" is opted into).
        """
        mode = self.limits.overflow_mode
        if mode in ("ub", "strict"):
            return True
        if mode == "wrap":
            return False
        # "auto": check language spec
        lang = self._current_func.language if self._current_func else ""
        if lang == "go":
            return False
        return True

    def _is_unsigned_expr(self, expr: IRExpr, state: SymbolicState) -> bool:
        """True iff `expr` represents a fixed-width unsigned integer."""
        if isinstance(expr.ir_type, IntType) and expr.ir_type.bit_width is not None and not expr.ir_type.signed:
            return True
        if isinstance(expr, Var):
            vt = state.var_types.get(expr.name)
            return isinstance(vt, IntType) and vt.bit_width is not None and not vt.signed
        if isinstance(expr, BinOp):
            return self._is_unsigned_expr(expr.left, state) or self._is_unsigned_expr(expr.right, state)
        if isinstance(expr, Old):
            return self._is_unsigned_expr(expr.expr, state)
        return False

    def _eval_expr(
        self,
        expr: IRExpr,
        state: SymbolicState,
        emit_safety: bool = True,
        in_old: bool = False,
    ) -> Any:
        """Translate an IRExpr into a Z3 expression under the given symbolic state."""
        env = state.old_env if in_old else state.env

        if isinstance(expr, Const):
            if isinstance(expr.value, bool):
                return z3.BoolVal(expr.value)
            if isinstance(expr.value, int):
                return z3.IntVal(expr.value)
            if isinstance(expr.value, float):
                if self.limits.float_mode == "ieee754":
                    return z3.FPVal(expr.value, z3.Float64())
                return z3.RealVal(str(expr.value))
            if isinstance(expr.value, str):
                return z3.StringVal(expr.value)
            if expr.value is None:
                return PY_NONE_VAL
            raise UnsupportedSyntaxError(f"Unsupported constant {expr.value!r}", expr.location)

        if isinstance(expr, Var):
            if expr.name in env:
                return env[expr.name]
            if expr.name in state.env and in_old:
                return state.env[expr.name]
            # Inside function body execution, unresolved global names (e.g. module
            # constants not in scope) must fail explicitly as UNSUPPORTED rather
            # than silently becoming unconstrained free symbolic variables.
            if emit_safety and not in_old:
                raise UnsupportedSyntaxError(
                    f"Unresolved variable or module global '{expr.name}' is not supported",
                    expr.location,
                )
            sym = _make_symbol(expr.name, expr.ir_type if expr.ir_type != INT_TYPE else INT_TYPE)
            env[expr.name] = sym
            if expr.name not in self.input_symbols and not expr.name.startswith("__"):
                self.input_symbols[expr.name] = sym
            return sym

        if isinstance(expr, Old):
            return self._eval_expr(expr.expr, state, emit_safety=False, in_old=True)

        if isinstance(expr, FieldAccess):
            # Flatten `self.balance` -> symbolic key "self.balance"
            if isinstance(expr.target, Var):
                key = f"{expr.target.name}.{expr.field_name}"
                if key in env:
                    return env[key]
                sym = _make_symbol(key, expr.ir_type if expr.ir_type else INT_TYPE)
                env[key] = sym
                if not in_old:
                    state.old_env.setdefault(key, sym)
                if key not in self.input_symbols:
                    self.input_symbols[key] = sym
                return sym
            raise UnsupportedSyntaxError(
                f"Nested field access '{expr.pretty()}' is not yet supported", expr.location
            )

        if isinstance(expr, UnaryOp):
            operand = self._eval_expr(expr.operand, state, emit_safety, in_old)
            if expr.op == "-":
                if z3.is_bool(operand):
                    operand = py_bool_to_int(operand)
                if z3.is_fp(operand):
                    return z3.fpNeg(operand)
                if z3.is_bv(operand) and not self._is_unsigned_expr(expr.operand, state):
                    if emit_safety and self._should_check_signed_overflow():
                        bits = operand.sort().size()
                        min_signed = z3.BitVecVal(1 << (bits - 1), bits)
                        self._check_implication(
                            state,
                            operand != min_signed,
                            PropertyType.RUNTIME_SAFETY,
                            f"No signed negation overflow: {expr.operand.pretty()} != INT{bits}_MIN",
                            expr.location,
                            f"Signed negation overflow on {expr.operand.pretty()} (INT{bits}_MIN)",
                        )
                return -operand
            if expr.op == "+":
                if z3.is_bool(operand):
                    operand = py_bool_to_int(operand)
                return operand
            if expr.op == "not":
                return z3.Not(py_to_bool(operand))
            if expr.op == "~":
                if z3.is_bv(operand):
                    return ~operand
                raise UnsupportedSyntaxError(
                    "Bitwise '~' is only supported on fixed-width bit-vectors (not unbounded Python int)",
                    expr.location,
                )
            raise UnsupportedSyntaxError(f"Unsupported unary operator '{expr.op}'", expr.location)

        if isinstance(expr, BinOp):
            left = self._eval_expr(expr.left, state, emit_safety, in_old)
            right = self._eval_expr(expr.right, state, emit_safety, in_old)

            # Sequence / string concatenation or repetition
            if expr.op == "+" and (z3.is_string(left) or z3.is_seq(left)):
                return z3.Concat(left, right)

            # IEEE 754 floating-point arithmetic
            if z3.is_fp(left) or z3.is_fp(right):
                if not z3.is_fp(left):
                    left = z3.fpRealToFP(z3.RNE(), z3.ToReal(left), right.sort()) if z3.is_int(left) else z3.FPVal(float(str(left)), right.sort())
                if not z3.is_fp(right):
                    right = z3.fpRealToFP(z3.RNE(), z3.ToReal(right), left.sort()) if z3.is_int(right) else z3.FPVal(float(str(right)), left.sort())
                rm = z3.RNE()
                if expr.op == "+":
                    return z3.fpAdd(rm, left, right)
                if expr.op == "-":
                    return z3.fpSub(rm, left, right)
                if expr.op == "*":
                    return z3.fpMul(rm, left, right)
                if expr.op == "/":
                    if emit_safety:
                        self._check_implication(
                            state,
                            z3.Not(z3.fpIsZero(right)),
                            PropertyType.RUNTIME_SAFETY,
                            f"IEEE 754 divisor non-zero: {expr.right.pretty()} != 0.0",
                            expr.location,
                            f"{expr.right.pretty()} != 0.0 (division by zero)",
                        )
                    return z3.fpDiv(rm, left, right)
                raise UnsupportedSyntaxError(
                    f"Operator '{expr.op}' is not supported in IEEE 754 float mode", expr.location
                )

            # Fixed-width bit-vector integer arithmetic (Go / C++ fixed-width types)
            if z3.is_bv(left) or z3.is_bv(right):
                bv_sort = left.sort() if z3.is_bv(left) else right.sort()
                is_unsigned = self._is_unsigned_expr(expr.left, state) or self._is_unsigned_expr(expr.right, state)
                if not z3.is_bv(left):
                    left = z3.BitVecVal(int(str(left)), bv_sort.size()) if z3.is_int_value(left) else z3.Int2BV(left, bv_sort.size())
                if not z3.is_bv(right):
                    right = z3.BitVecVal(int(str(right)), bv_sort.size()) if z3.is_int_value(right) else z3.Int2BV(right, bv_sort.size())
                check_overflow = (
                    (self.limits.overflow_mode == "strict")
                    if is_unsigned
                    else self._should_check_signed_overflow()
                )
                if expr.op == "+":
                    if emit_safety and check_overflow:
                        no_ov = (
                            z3.BVAddNoOverflow(left, right, False)
                            if is_unsigned
                            else z3.And(z3.BVAddNoOverflow(left, right, True), z3.BVAddNoUnderflow(left, right))
                        )
                        kind_label = "unsigned" if is_unsigned else "signed"
                        self._check_implication(
                            state,
                            no_ov,
                            PropertyType.RUNTIME_SAFETY,
                            f"No {kind_label} integer overflow: {expr.pretty()}",
                            expr.location,
                            f"Integer overflow ({kind_label}) in {expr.pretty()}",
                        )
                    return left + right
                if expr.op == "-":
                    if emit_safety and check_overflow:
                        no_ov = (
                            z3.BVSubNoUnderflow(left, right, False)
                            if is_unsigned
                            else z3.And(z3.BVSubNoOverflow(left, right), z3.BVSubNoUnderflow(left, right, True))
                        )
                        kind_label = "unsigned" if is_unsigned else "signed"
                        self._check_implication(
                            state,
                            no_ov,
                            PropertyType.RUNTIME_SAFETY,
                            f"No {kind_label} integer underflow/overflow: {expr.pretty()}",
                            expr.location,
                            f"Integer overflow/underflow ({kind_label}) in {expr.pretty()}",
                        )
                    return left - right
                if expr.op == "*":
                    if emit_safety and check_overflow:
                        no_ov = (
                            z3.BVMulNoOverflow(left, right, False)
                            if is_unsigned
                            else z3.And(z3.BVMulNoOverflow(left, right, True), z3.BVMulNoUnderflow(left, right))
                        )
                        kind_label = "unsigned" if is_unsigned else "signed"
                        self._check_implication(
                            state,
                            no_ov,
                            PropertyType.RUNTIME_SAFETY,
                            f"No {kind_label} integer overflow: {expr.pretty()}",
                            expr.location,
                            f"Integer overflow ({kind_label}) in {expr.pretty()}",
                        )
                    return left * right
                if expr.op in ("/", "//"):
                    if emit_safety:
                        bits = bv_sort.size()
                        self._check_implication(
                            state,
                            right != z3.BitVecVal(0, bits),
                            PropertyType.RUNTIME_SAFETY,
                            f"Division divisor non-zero: {expr.right.pretty()} != 0",
                            expr.location,
                            f"{expr.right.pretty()} != 0 (division by zero)",
                        )
                        if not is_unsigned and self._should_check_signed_overflow():
                            min_signed = z3.BitVecVal(1 << (bits - 1), bits)
                            neg_one = z3.BitVecVal(-1, bits)
                            self._check_implication(
                                state,
                                z3.Not(z3.And(left == min_signed, right == neg_one)),
                                PropertyType.RUNTIME_SAFETY,
                                f"No signed division overflow: not ({expr.left.pretty()} == INT{bits}_MIN and {expr.right.pretty()} == -1)",
                                expr.location,
                                f"Signed division overflow (INT{bits}_MIN / -1) in {expr.pretty()}",
                            )
                    return z3.UDiv(left, right) if is_unsigned else (left / right)
                if expr.op == "%":
                    if emit_safety:
                        bits = bv_sort.size()
                        self._check_implication(
                            state,
                            right != z3.BitVecVal(0, bits),
                            PropertyType.RUNTIME_SAFETY,
                            f"Modulo divisor non-zero: {expr.right.pretty()} != 0",
                            expr.location,
                            f"{expr.right.pretty()} != 0 (modulo by zero)",
                        )
                        if not is_unsigned and self._should_check_signed_overflow():
                            min_signed = z3.BitVecVal(1 << (bits - 1), bits)
                            neg_one = z3.BitVecVal(-1, bits)
                            self._check_implication(
                                state,
                                z3.Not(z3.And(left == min_signed, right == neg_one)),
                                PropertyType.RUNTIME_SAFETY,
                                f"No signed remainder overflow: not ({expr.left.pretty()} == INT{bits}_MIN and {expr.right.pretty()} == -1)",
                                expr.location,
                                f"Signed remainder overflow (INT{bits}_MIN % -1) in {expr.pretty()}",
                            )
                    return z3.URem(left, right) if is_unsigned else z3.SRem(left, right)
                if expr.op == "&":
                    return left & right
                if expr.op == "|":
                    return left | right
                if expr.op == "^":
                    return left ^ right
                if expr.op == "<<":
                    return left << right
                if expr.op == ">>":
                    return z3.LShR(left, right) if is_unsigned else (left >> right)
                raise UnsupportedSyntaxError(
                    f"Operator '{expr.op}' is not supported for fixed-width bit-vectors", expr.location
                )

            # Promote bool to int in arithmetic
            if z3.is_bool(left):
                left = py_bool_to_int(left)
            if z3.is_bool(right):
                right = py_bool_to_int(right)

            if expr.op in ("+", "-", "*"):
                if not (z3.is_arith(left) and z3.is_arith(right)):
                    raise UnsupportedSyntaxError(
                        f"Operator '{expr.op}' unsupported for sorts {left.sort()} and {right.sort()}",
                        expr.location,
                    )
            if expr.op == "+":
                return left + right
            if expr.op == "-":
                return left - right
            if expr.op == "*":
                return left * right
            if expr.op == "//":
                if emit_safety:
                    self._check_implication(
                        state,
                        right != 0,
                        PropertyType.RUNTIME_SAFETY,
                        f"Floor division divisor non-zero: {expr.right.pretty()} != 0",
                        expr.location,
                        f"{expr.right.pretty()} != 0 (division by zero)",
                    )
                if z3.is_int(left) and z3.is_int(right):
                    return py_floor_div(left, right)
                return left / right
            if expr.op == "%":
                if emit_safety:
                    self._check_implication(
                        state,
                        right != 0,
                        PropertyType.RUNTIME_SAFETY,
                        f"Modulo divisor non-zero: {expr.right.pretty()} != 0",
                        expr.location,
                        f"{expr.right.pretty()} != 0 (modulo by zero)",
                    )
                if z3.is_int(left) and z3.is_int(right):
                    return py_mod(left, right)
                raise UnsupportedSyntaxError(
                    "Floating-point modulo is not yet supported", expr.location
                )
            if expr.op == "/":
                if emit_safety:
                    self._check_implication(
                        state,
                        right != 0,
                        PropertyType.RUNTIME_SAFETY,
                        f"Division divisor non-zero: {expr.right.pretty()} != 0",
                        expr.location,
                        f"{expr.right.pretty()} != 0 (division by zero)",
                    )
                if z3.is_int(left):
                    left = z3.ToReal(left)
                if z3.is_int(right):
                    right = z3.ToReal(right)
                return left / right
            if expr.op == "**":
                if isinstance(expr.right, Const) and isinstance(expr.right.value, int) and not isinstance(expr.right.value, bool):
                    if expr.right.value >= 0 and expr.right.value <= 12:
                        return py_pow_const(left, expr.right.value)
                raise UnsupportedSyntaxError(
                    "Exponentiation is only supported for small non-negative constant integer exponents (0..12)",
                    expr.location,
                )
            raise UnsupportedSyntaxError(f"Unsupported binary operator '{expr.op}'", expr.location)

        if isinstance(expr, BoolOp):
            # Exact Python short-circuit value semantics:
            #   `a and b` returns `a` if falsy, else `b`
            #   `a or b`  returns `a` if truthy, else `b`
            # Each subsequent operand is only safety-checked when prior operands
            # have not short-circuited.
            vals: list[Any] = []
            bools: list[z3.BoolRef] = []
            sc_state = state.clone()
            for v in expr.values:
                raw_v = self._eval_expr(v, sc_state, emit_safety, in_old)
                if isinstance(raw_v, _SymDict):
                    raise UnsupportedSyntaxError(
                        f"Boolean operator '{expr.op}' is not yet supported on dictionaries",
                        expr.location,
                    )
                pv = py_to_bool(raw_v)
                vals.append(raw_v)
                bools.append(pv)
                sc_state.path_conditions.append(pv if expr.op == "and" else z3.Not(pv))

            if len(vals) == 1:
                return vals[0]
            if all(z3.is_bool(v) for v in vals):
                return z3.And(*bools) if expr.op == "and" else z3.Or(*bools)

            # Non-boolean operands: preserve exact operand values using z3.If.
            sorts = {v.sort() for v in vals}
            if len(sorts) > 1:
                if sorts == {z3.IntSort(), z3.RealSort()}:
                    vals = [z3.ToReal(v) if z3.is_int(v) else v for v in vals]
                else:
                    raise UnsupportedSyntaxError(
                        f"Boolean operator '{expr.op}' with incompatible operand sorts: {[str(s) for s in sorts]}",
                        expr.location,
                    )
            acc = vals[-1]
            for raw_v, pv in reversed(list(zip(vals[:-1], bools[:-1]))):
                acc = z3.If(pv, acc, raw_v) if expr.op == "and" else z3.If(pv, raw_v, acc)
            return acc

        if isinstance(expr, Implies):
            ant = py_to_bool(self._eval_expr(expr.antecedent, state, False, in_old))
            cons = py_to_bool(self._eval_expr(expr.consequent, state, False, in_old))
            return z3.Implies(ant, cons)

        if isinstance(expr, Compare):
            left = self._eval_expr(expr.left, state, emit_safety, in_old)
            clauses: list[z3.BoolRef] = []
            cur = left
            cur_ir: IRExpr = expr.left
            for op, comp_expr in zip(expr.ops, expr.comparators):
                right = self._eval_expr(comp_expr, state, emit_safety, in_old)
                if z3.is_fp(cur) or z3.is_fp(right):
                    if not z3.is_fp(cur):
                        cur = z3.fpRealToFP(z3.RNE(), z3.ToReal(cur), right.sort()) if z3.is_int(cur) else z3.FPVal(float(str(cur)), right.sort())
                    if not z3.is_fp(right):
                        right = z3.fpRealToFP(z3.RNE(), z3.ToReal(right), cur.sort()) if z3.is_int(right) else z3.FPVal(float(str(right)), cur.sort())
                    if op == "==":
                        clauses.append(z3.fpEQ(cur, right))
                    elif op == "!=":
                        clauses.append(z3.Not(z3.fpEQ(cur, right)))
                    elif op == "<":
                        clauses.append(z3.fpLT(cur, right))
                    elif op == "<=":
                        clauses.append(z3.fpLEQ(cur, right))
                    elif op == ">":
                        clauses.append(z3.fpGT(cur, right))
                    elif op == ">=":
                        clauses.append(z3.fpGEQ(cur, right))
                    else:
                        raise UnsupportedSyntaxError(f"Unsupported FP comparison '{op}'", expr.location)
                    cur = right
                    cur_ir = comp_expr
                    continue
                if z3.is_bv(cur) or z3.is_bv(right):
                    bv_sort = cur.sort() if z3.is_bv(cur) else right.sort()
                    is_unsigned = self._is_unsigned_expr(cur_ir, state) or self._is_unsigned_expr(comp_expr, state)
                    if not z3.is_bv(cur):
                        cur = z3.BitVecVal(int(str(cur)), bv_sort.size()) if z3.is_int_value(cur) else z3.Int2BV(cur, bv_sort.size())
                    if not z3.is_bv(right):
                        right = z3.BitVecVal(int(str(right)), bv_sort.size()) if z3.is_int_value(right) else z3.Int2BV(right, bv_sort.size())
                    if is_unsigned and op in ("<", "<=", ">", ">="):
                        clauses.append(
                            {
                                "<": z3.ULT(cur, right),
                                "<=": z3.ULE(cur, right),
                                ">": z3.UGT(cur, right),
                                ">=": z3.UGE(cur, right),
                            }[op]
                        )
                        cur = right
                        cur_ir = comp_expr
                        continue
                if op in ("<", "<=", ">", ">=", "==", "!=") and (isinstance(cur, _SymDict) or isinstance(right, _SymDict)):
                    raise UnsupportedSyntaxError(
                        f"Comparison '{op}' is not yet supported on dictionaries",
                        expr.location,
                    )
                if op in ("<", "<=", ">", ">=") and cur.sort() != right.sort():
                    if {cur.sort(), right.sort()} == {z3.IntSort(), z3.RealSort()}:
                        cur = z3.ToReal(cur) if z3.is_int(cur) else cur
                        right = z3.ToReal(right) if z3.is_int(right) else right
                    else:
                        raise UnsupportedSyntaxError(
                            f"Comparison '{op}' unsupported for sorts {cur.sort()} and {right.sort()}",
                            expr.location,
                        )
                if op in ("==", "!=") and cur.sort() != right.sort() and not (
                    (z3.is_bool(cur) and z3.is_int(right)) or (z3.is_int(cur) and z3.is_bool(right))
                ):
                    if {cur.sort(), right.sort()} == {z3.IntSort(), z3.RealSort()}:
                        cur = z3.ToReal(cur) if z3.is_int(cur) else cur
                        right = z3.ToReal(right) if z3.is_int(right) else right
                    else:
                        clauses.append(z3.BoolVal(op == "!="))
                        cur = right
                        cur_ir = comp_expr
                        continue
                if op == "==":
                    if z3.is_bool(cur) and z3.is_int(right):
                        cur = py_bool_to_int(cur)
                    elif z3.is_int(cur) and z3.is_bool(right):
                        right = py_bool_to_int(right)
                    clauses.append(cur == right)
                elif op == "!=":
                    if z3.is_bool(cur) and z3.is_int(right):
                        cur = py_bool_to_int(cur)
                    elif z3.is_int(cur) and z3.is_bool(right):
                        right = py_bool_to_int(right)
                    clauses.append(cur != right)
                elif op == "<":
                    clauses.append(cur < right)
                elif op == "<=":
                    clauses.append(cur <= right)
                elif op == ">":
                    clauses.append(cur > right)
                elif op == ">=":
                    clauses.append(cur >= right)
                elif op == "in":
                    if isinstance(right, _SymDict):
                        cur_k = py_bool_to_int(cur) if z3.is_bool(cur) else cur
                        if right.is_empty_untyped:
                            clauses.append(z3.BoolVal(False))
                        elif right.key_sort == cur_k.sort():
                            clauses.append(z3.Select(right.present, cur_k))
                        else:
                            clauses.append(z3.BoolVal(False))
                    elif z3.is_string(right) and z3.is_string(cur):
                        clauses.append(z3.Contains(right, cur))
                    elif z3.is_seq(right) and right.sort().basis() == cur.sort():
                        clauses.append(z3.Contains(right, z3.Unit(cur)))
                    elif z3.is_array(right) and right.sort().domain() == cur.sort() and z3.is_bool(z3.Select(right, cur)):
                        clauses.append(z3.Select(right, cur))
                    else:
                        raise UnsupportedSyntaxError(
                            f"'in' operator unsupported for {cur.sort()} in {right.sort()}", expr.location
                        )
                elif op == "not in":
                    if isinstance(right, _SymDict):
                        cur_k = py_bool_to_int(cur) if z3.is_bool(cur) else cur
                        if right.is_empty_untyped:
                            clauses.append(z3.BoolVal(True))
                        elif right.key_sort == cur_k.sort():
                            clauses.append(z3.Not(z3.Select(right.present, cur_k)))
                        else:
                            clauses.append(z3.BoolVal(True))
                    elif z3.is_string(right) and z3.is_string(cur):
                        clauses.append(z3.Not(z3.Contains(right, cur)))
                    elif z3.is_seq(right) and right.sort().basis() == cur.sort():
                        clauses.append(z3.Not(z3.Contains(right, z3.Unit(cur))))
                    elif z3.is_array(right) and right.sort().domain() == cur.sort() and z3.is_bool(z3.Select(right, cur)):
                        clauses.append(z3.Not(z3.Select(right, cur)))
                    else:
                        raise UnsupportedSyntaxError(
                            f"'not in' operator unsupported for {cur.sort()} in {right.sort()}", expr.location
                        )
                elif op == "is":
                    if isinstance(cur, _SymDict) or isinstance(right, _SymDict):
                        clauses.append(z3.BoolVal(cur is right))
                    elif cur.sort() != right.sort():
                        clauses.append(z3.BoolVal(False))
                    else:
                        clauses.append(cur == right)
                elif op == "is not":
                    if isinstance(cur, _SymDict) or isinstance(right, _SymDict):
                        clauses.append(z3.BoolVal(cur is not right))
                    elif cur.sort() != right.sort():
                        clauses.append(z3.BoolVal(True))
                    else:
                        clauses.append(cur != right)
                else:
                    raise UnsupportedSyntaxError(f"Unsupported comparison '{op}'", expr.location)
                cur = right
                cur_ir = comp_expr
            return z3.And(*clauses) if len(clauses) > 1 else clauses[0]

        if isinstance(expr, IfExpr):
            cond = py_to_bool(self._eval_expr(expr.condition, state, emit_safety, in_old))
            then_v = self._eval_expr(expr.then_expr, state, False, in_old)
            else_v = self._eval_expr(expr.else_expr, state, False, in_old)
            if then_v.sort() != else_v.sort():
                if {then_v.sort(), else_v.sort()} == {z3.IntSort(), z3.RealSort()}:
                    then_v = z3.ToReal(then_v) if z3.is_int(then_v) else then_v
                    else_v = z3.ToReal(else_v) if z3.is_int(else_v) else else_v
                else:
                    raise UnsupportedSyntaxError(
                        f"Incompatible branch sorts in conditional expression: {then_v.sort()} vs {else_v.sort()}",
                        expr.location,
                    )
            return z3.If(cond, then_v, else_v)

        if isinstance(expr, Quantifier):
            q_vars = [z3.Const(name, _z3_sort_for_type(t)) for name, t in expr.variables]
            saved = {name: state.env.get(name) for name, _ in expr.variables}
            for (name, _), zv in zip(expr.variables, q_vars):
                state.env[name] = zv
            try:
                body = py_to_bool(self._eval_expr(expr.body, state, emit_safety=False, in_old=in_old))
            finally:
                for name, prev in saved.items():
                    if prev is None:
                        state.env.pop(name, None)
                    else:
                        state.env[name] = prev
            return z3.ForAll(q_vars, body) if expr.kind == "forall" else z3.Exists(q_vars, body)

        if isinstance(expr, (ListLit, TupleLit)):
            if not expr.elements:
                return z3.Empty(z3.SeqSort(z3.IntSort()))
            vals = [self._eval_expr(e, state, emit_safety, in_old) for e in expr.elements]
            sorts = {v.sort() for v in vals}
            if len(sorts) > 1:
                if sorts == {z3.IntSort(), z3.RealSort()}:
                    vals = [z3.ToReal(v) if z3.is_int(v) else v for v in vals]
                else:
                    raise UnsupportedSyntaxError(
                        f"Heterogeneous sequence sorts are not yet supported: {[str(s) for s in sorts]}",
                        expr.location,
                    )
            units = [z3.Unit(v) for v in vals]
            return z3.Concat(*units) if len(units) > 1 else units[0]

        if isinstance(expr, Index):
            target = self._eval_expr(expr.target, state, emit_safety, in_old)
            idx = self._eval_expr(expr.index, state, emit_safety, in_old)
            if isinstance(target, _SymDict):
                idx = py_bool_to_int(idx) if z3.is_bool(idx) else idx
                if target.is_empty_untyped:
                    if emit_safety:
                        self._check_implication(
                            state,
                            z3.BoolVal(False),
                            PropertyType.RUNTIME_SAFETY,
                            f"Dictionary key present: {expr.pretty()}",
                            expr.location,
                            f"KeyError on {expr.pretty()}",
                        )
                    return z3.IntVal(0)
                if target.key_sort != idx.sort():
                    raise UnsupportedSyntaxError(
                        f"Dictionary key sort mismatch: expected {target.key_sort}, got {idx.sort()}",
                        expr.location,
                    )
                if emit_safety:
                    self._check_implication(
                        state,
                        z3.Select(target.present, idx),
                        PropertyType.RUNTIME_SAFETY,
                        f"Dictionary key present: {expr.pretty()}",
                        expr.location,
                        f"KeyError on {expr.pretty()}",
                    )
                return z3.Select(target.vals, idx)
            if z3.is_seq(target) or z3.is_string(target):
                length = z3.Length(target)
                if emit_safety:
                    self._check_implication(
                        state,
                        py_index_in_bounds(idx, length),
                        PropertyType.RUNTIME_SAFETY,
                        f"Index within bounds: {expr.pretty()}",
                        expr.location,
                        f"IndexError on {expr.pretty()}",
                    )
                norm = py_normalize_index(idx, length)
                if z3.is_string(target):
                    return z3.SubString(target, norm, z3.IntVal(1))
                return target[norm]
            if z3.is_array(target):
                return z3.Select(target, idx)
            raise UnsupportedSyntaxError(
                f"Indexing unsupported for sort {target.sort()}", expr.location
            )

        if isinstance(expr, Slice):
            target = self._eval_expr(expr.target, state, emit_safety, in_old)
            if not (z3.is_seq(target) or z3.is_string(target)):
                raise UnsupportedSyntaxError("Slicing only supported on strings/sequences", expr.location)
            if expr.step is not None:
                raise UnsupportedSyntaxError("Slice step is not yet supported", expr.location)
            length = z3.Length(target)
            lo = (
                py_normalize_index(self._eval_expr(expr.lower, state, emit_safety, in_old), length)
                if expr.lower is not None
                else z3.IntVal(0)
            )
            hi = (
                py_normalize_index(self._eval_expr(expr.upper, state, emit_safety, in_old), length)
                if expr.upper is not None
                else length
            )
            lo_clamped = z3.If(lo < 0, z3.IntVal(0), z3.If(lo > length, length, lo))
            hi_clamped = z3.If(hi < 0, z3.IntVal(0), z3.If(hi > length, length, hi))
            size = z3.If(hi_clamped > lo_clamped, hi_clamped - lo_clamped, z3.IntVal(0))
            return z3.Extract(target, lo_clamped, size)

        if isinstance(expr, MethodCall):
            target = self._eval_expr(expr.target, state, emit_safety, in_old)
            if isinstance(target, _SymDict) and expr.method_name == "get" and 1 <= len(expr.args) <= 2:
                key = self._eval_expr(expr.args[0], state, emit_safety, in_old)
                key = py_bool_to_int(key) if z3.is_bool(key) else key
                if len(expr.args) == 1:
                    if target.is_empty_untyped or target.key_sort != key.sort():
                        return PY_NONE_VAL
                    raise UnsupportedSyntaxError(
                        "dict.get(key) without an explicit default can return None or a value; "
                        "use dict.get(key, default) or guard with 'if key in d:'",
                        expr.location,
                    )
                default_val = self._eval_expr(expr.args[1], state, emit_safety, in_old)
                if target.is_empty_untyped or target.key_sort != key.sort():
                    return default_val
                if default_val.sort() != target.val_sort:
                    if {default_val.sort(), target.val_sort} == {z3.IntSort(), z3.RealSort()}:
                        default_val = z3.ToReal(default_val) if z3.is_int(default_val) else default_val
                        vals_arr = target.vals
                    else:
                        raise UnsupportedSyntaxError(
                            f"Incompatible default sort {default_val.sort()} for dict.get() value sort {target.val_sort}",
                            expr.location,
                        )
                else:
                    vals_arr = target.vals
                return z3.If(z3.Select(target.present, key), z3.Select(vals_arr, key), default_val)
            if expr.method_name == "startswith" and len(expr.args) == 1 and z3.is_string(target):
                prefix = self._eval_expr(expr.args[0], state, emit_safety, in_old)
                return z3.PrefixOf(prefix, target)
            if expr.method_name == "endswith" and len(expr.args) == 1 and z3.is_string(target):
                suffix = self._eval_expr(expr.args[0], state, emit_safety, in_old)
                return z3.SuffixOf(suffix, target)
            if expr.method_name == "append" and len(expr.args) == 1 and z3.is_seq(target):
                raise UnsupportedSyntaxError(
                    "In-place '.append()' inside an expression is not yet supported; use it as a standalone statement",
                    expr.location,
                )
            raise UnsupportedSyntaxError(
                f"Method call '.{expr.method_name}()' is not yet supported", expr.location
            )

        if isinstance(expr, Call):
            return self._eval_call(expr, state, emit_safety, in_old)

        if isinstance(expr, DictLit):
            if not expr.keys:
                k_sort = z3.IntSort()
                v_sort = z3.IntSort()
                return _SymDict(
                    vals=z3.K(k_sort, z3.IntVal(0)),
                    present=z3.K(k_sort, z3.BoolVal(False)),
                    size=z3.IntVal(0),
                    key_sort=k_sort,
                    val_sort=v_sort,
                    is_empty_untyped=True,
                )
            k_vals = [
                py_bool_to_int(kv) if z3.is_bool(kv) else kv
                for kv in (self._eval_expr(k, state, emit_safety, in_old) for k in expr.keys)
            ]
            v_vals = [self._eval_expr(v, state, emit_safety, in_old) for v in expr.values]
            k_sorts = {k.sort() for k in k_vals}
            v_sorts = {v.sort() for v in v_vals}
            if len(k_sorts) != 1:
                raise UnsupportedSyntaxError(
                    f"Heterogeneous dict key sorts are not yet supported: {[str(s) for s in k_sorts]}",
                    expr.location,
                )
            if len(v_sorts) > 1:
                if v_sorts == {z3.IntSort(), z3.RealSort()}:
                    v_vals = [z3.ToReal(v) if z3.is_int(v) else v for v in v_vals]
                    v_sorts = {z3.RealSort()}
                else:
                    raise UnsupportedSyntaxError(
                        f"Heterogeneous dict value sorts are not yet supported: {[str(s) for s in v_sorts]}",
                        expr.location,
                    )
            k_sort = next(iter(k_sorts))
            v_sort = next(iter(v_sorts))
            vals_arr = z3.Const(self._fresh("dict_vals"), z3.ArraySort(k_sort, v_sort))
            present_arr = z3.K(k_sort, z3.BoolVal(False))
            size_expr: Any = z3.IntVal(0)
            for kv, vv in zip(k_vals, v_vals):
                vals_arr = z3.Store(vals_arr, kv, vv)
                size_expr = z3.If(z3.Select(present_arr, kv), size_expr, size_expr + 1)
                present_arr = z3.Store(present_arr, kv, z3.BoolVal(True))
            return _SymDict(
                vals=vals_arr,
                present=present_arr,
                size=size_expr,
                key_sort=k_sort,
                val_sort=v_sort,
                is_empty_untyped=False,
            )

        if isinstance(expr, SetLit):
            raise UnsupportedSyntaxError(
                f"Literal '{type(expr).__name__}' is not yet fully supported in symbolic engine",
                expr.location,
            )

        raise UnsupportedSyntaxError(
            f"Unsupported IR expression '{type(expr).__name__}'", expr.location
        )

    def _eval_call(
        self,
        expr: Call,
        state: SymbolicState,
        emit_safety: bool,
        in_old: bool,
    ) -> Any:
        name = expr.func_name

        if name == "abs" and len(expr.args) == 1:
            return py_abs(self._eval_expr(expr.args[0], state, emit_safety, in_old))
        if name == "min" and len(expr.args) >= 2:
            vals = [self._eval_expr(a, state, emit_safety, in_old) for a in expr.args]
            return py_min(vals)
        if name == "max" and len(expr.args) >= 2:
            vals = [self._eval_expr(a, state, emit_safety, in_old) for a in expr.args]
            return py_max(vals)
        if name == "len" and len(expr.args) == 1:
            arg = self._eval_expr(expr.args[0], state, emit_safety, in_old)
            if isinstance(arg, _SymDict):
                return arg.size
            if z3.is_seq(arg) or z3.is_string(arg):
                return z3.Length(arg)
            raise UnsupportedSyntaxError(
                f"len() unsupported for sort {arg.sort()}", expr.location
            )
        if name == "int" and len(expr.args) == 1:
            arg = self._eval_expr(expr.args[0], state, emit_safety, in_old)
            if z3.is_bool(arg):
                return py_bool_to_int(arg)
            if z3.is_int(arg):
                return arg
            if z3.is_real(arg):
                return z3.ToInt(arg)
        if name == "bool" and len(expr.args) == 1:
            arg = self._eval_expr(expr.args[0], state, emit_safety, in_old)
            return py_to_bool(arg)

        # Contract composition / recursion
        if name in self.known_functions:
            callee = self.known_functions[name]
            arg_vals = [self._eval_expr(a, state, emit_safety, in_old) for a in expr.args]
            # Without callee mutation summaries, passing mutable containers into a call
            # can hide side effects from the caller. Fail loudly as UNSUPPORTED.
            if any(self._is_mutable_val(v) for v in arg_vals):
                raise UnsupportedSyntaxError(
                    f"Passing mutable argument to '{name}()' is not yet supported without mutation summaries",
                    expr.location,
                )

            # Recursive call termination check via @decreases
            if (
                self._current_func is not None
                and callee.name == self._current_func.name
                and self._current_func.contract.decreases
            ):
                caller_dec_expr = self._current_func.contract.decreases[0][1]
                cur_measure = self._eval_expr(caller_dec_expr, state, emit_safety=False, in_old=True)
                rec_state = state.clone()
                for param, val in zip(callee.params, arg_vals):
                    rec_state.env[param.name] = val
                    rec_state.old_env[param.name] = val
                next_measure = self._eval_expr(caller_dec_expr, rec_state, emit_safety=False, in_old=False)
                self._check_implication(
                    state,
                    z3.And(next_measure >= 0, next_measure < cur_measure),
                    PropertyType.TERMINATION,
                    f"Recursive call to '{name}' strictly decreases termination measure",
                    expr.location,
                    f"{caller_dec_expr.pretty()} strictly decreases on recursive call",
                )

            # Check callee preconditions at call site
            if emit_safety and callee.contract.requires:
                call_state = state.clone()
                for param, val in zip(callee.params, arg_vals):
                    call_state.env[param.name] = val
                    call_state.old_env[param.name] = val
                for raw_req, req_expr, req_loc in callee.contract.requires:
                    req_z3 = py_to_bool(self._eval_expr(req_expr, call_state, emit_safety=False))
                    self._check_implication(
                        state,
                        req_z3,
                        PropertyType.CALL_PRECONDITION,
                        f"Call to '{name}' satisfies precondition: {raw_req}",
                        expr.location,
                        f"Precondition '{raw_req}' of '{name}'",
                    )

            # Modular contract assumption if callee has postconditions
            if callee.contract.ensures:
                ret_sym = _make_symbol(self._fresh(f"{name}_ret"), callee.return_type)
                post_state = state.clone()
                for param, val in zip(callee.params, arg_vals):
                    post_state.env[param.name] = val
                    post_state.old_env[param.name] = val
                post_state.env["result"] = ret_sym
                for _raw_ens, ens_expr, _ens_loc in callee.contract.ensures:
                    ens_z3 = py_to_bool(self._eval_expr(ens_expr, post_state, emit_safety=False))
                    state.path_conditions.append(ens_z3)
                return ret_sym

            # Inline non-recursive uncontracted helper within recursion depth limit
            if not callee.is_recursive and self._depth < self.limits.max_recursion_depth:
                self._depth += 1
                try:
                    sub_state = SymbolicState(
                        env={p.name: v for p, v in zip(callee.params, arg_vals)},
                        old_env={p.name: v for p, v in zip(callee.params, arg_vals)},
                        path_conditions=list(state.path_conditions),
                        trace=list(state.trace) + [f"call {callee.name}"],
                    )
                    exits = self._exec_block(callee.body, sub_state)
                    if len(exits) == 1 and exits[0].return_value is not None:
                        return exits[0].return_value
                finally:
                    self._depth -= 1

        raise UnsupportedSyntaxError(
            f"Call to '{name}()' is not supported without a formal contract", expr.location
        )

    def _exec_block(
        self,
        stmts: tuple[IRStmt, ...],
        state: SymbolicState,
    ) -> list[SymbolicState]:
        states = [state]
        for stmt in stmts:
            next_states: list[SymbolicState] = []
            for st in states:
                if st.terminated or st.broke or st.continued or st.raised is not None:
                    next_states.append(st)
                    continue
                next_states.extend(self._exec_stmt(stmt, st))
                if len(next_states) > self.limits.max_paths:
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Path limit exceeded ({self.limits.max_paths})",
                        location=stmt.location,
                        status=ObligationStatus.INCONCLUSIVE,
                        reason=f"Symbolic execution exceeded max_paths={self.limits.max_paths}",
                    )
                    raise ResourceLimitError("max_paths exceeded", stmt.location)
            states = next_states
        return states

    def _exec_stmt(self, stmt: IRStmt, state: SymbolicState) -> list[SymbolicState]:
        if isinstance(stmt, PassStmt):
            return [state]

        if isinstance(stmt, UnsupportedStmt):
            self.has_unsupported = True
            self._record_obligation(
                prop_type=PropertyType.POSTCONDITION,
                description=f"Unsupported construct: {stmt.construct}",
                location=stmt.location,
                status=ObligationStatus.UNSUPPORTED,
                reason=stmt.reason,
            )
            state.raised = "__UNSUPPORTED__"
            state.terminated = True
            return [state]

        if isinstance(stmt, BreakStmt):
            state.broke = True
            return [state]

        if isinstance(stmt, ContinueStmt):
            state.continued = True
            return [state]

        if isinstance(stmt, ReturnStmt):
            if stmt.value is not None:
                try:
                    state.return_value = self._eval_expr(stmt.value, state, emit_safety=True)
                except UnsupportedSyntaxError as exc:
                    self.has_unsupported = True
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description="Unsupported return expression",
                        location=exc.location or stmt.location,
                        status=ObligationStatus.UNSUPPORTED,
                        reason=exc.message,
                    )
                    state.raised = "__UNSUPPORTED__"
            else:
                if self._current_func is not None and self._current_func.language == "python":
                    state.return_value = PY_NONE_VAL
                else:
                    state.return_value = z3.IntVal(0)
            state.trace.append(f"line {stmt.location.line}: return")
            state.terminated = True
            return [state]

        if isinstance(stmt, RaiseStmt):
            exc_name = stmt.exc_type or "Exception"
            allowed_raises = (
                set(self._current_func.contract.raises) if self._current_func else set()
            )
            if exc_name in allowed_raises or "Exception" in allowed_raises:
                self._record_obligation(
                    prop_type=PropertyType.EXCEPTION_SAFETY,
                    description=f"Declared exception '{exc_name}' may be raised",
                    location=stmt.location,
                    status=ObligationStatus.PASS,
                )
            else:
                self._check_implication(
                    state,
                    z3.BoolVal(False),
                    PropertyType.EXCEPTION_SAFETY,
                    f"Unexpected exception '{exc_name}' must be unreachable",
                    stmt.location,
                    f"Unexpected raise {exc_name}",
                )
            state.raised = exc_name
            state.terminated = True
            return [state]

        if isinstance(stmt, AssignStmt):
            try:
                val = self._eval_expr(stmt.value, state, emit_safety=True)
            except UnsupportedSyntaxError as exc:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported assignment to '{stmt.target}'",
                    location=exc.location or stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )
                state.raised = "__UNSUPPORTED__"
                state.terminated = True
                return [state]
            state.env[stmt.target] = val
            # Track mutable container aliasing (lists and dicts; strings are immutable).
            is_mutable = isinstance(val, _SymDict) or (z3.is_seq(val) and not z3.is_string(val))
            if is_mutable:
                if isinstance(stmt.value, Var) and stmt.value.name in state.env:
                    src_id = state.obj_ids.get(stmt.value.name)
                    if src_id is None:
                        self._obj_counter += 1
                        src_id = self._obj_counter
                        state.obj_ids[stmt.value.name] = src_id
                    state.obj_ids[stmt.target] = src_id
                elif isinstance(stmt.value, (ListLit, DictLit, SetLit)):
                    # Outer container is newly allocated, but any mutable variable stored inside it
                    # (e.g. `box = [a]`) is now a nested/escaping reference — taint those vars (-1).
                    self._taint_free_mutable_vars(state, stmt.value)
                    self._obj_counter += 1
                    state.obj_ids[stmt.target] = self._obj_counter
                elif isinstance(stmt.value, BinOp) and stmt.value.op == "+":
                    if self._is_nested_mutable_seq(val):
                        self._taint_free_mutable_vars(state, stmt.value)
                        state.obj_ids[stmt.target] = -1
                    else:
                        self._obj_counter += 1
                        state.obj_ids[stmt.target] = self._obj_counter
                else:
                    # Indirect/conditional alias (e.g. `a if cond else [1]`, `a or [1]`, calls):
                    # taint referenced mutable vars FIRST while target still holds its old alias
                    # group (handles self-rebinding `a = a or [1]`), THEN mark target unknown (-1).
                    self._taint_free_mutable_vars(state, stmt.value)
                    state.obj_ids[stmt.target] = -1
            else:
                state.obj_ids.pop(stmt.target, None)
            if stmt.annotation is not None:
                state.var_types[stmt.target] = stmt.annotation
            elif self._is_unsigned_expr(stmt.value, state) and z3.is_bv(val):
                state.var_types[stmt.target] = IntType(bit_width=val.sort().size(), signed=False)
            state.trace.append(f"line {stmt.location.line}: {stmt.target} = ...")
            return [state]

        if isinstance(stmt, FieldAssignStmt):
            key = f"{stmt.target_obj}.{stmt.field_name}"
            try:
                val = self._eval_expr(stmt.value, state, emit_safety=True)
            except UnsupportedSyntaxError as exc:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported field assignment '{key}'",
                    location=exc.location or stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )
                state.raised = "__UNSUPPORTED__"
                state.terminated = True
                return [state]
            state.old_env.setdefault(key, state.env.get(key, _make_symbol(key)))
            state.env[key] = val
            state.modified_fields.add(key)
            state.trace.append(f"line {stmt.location.line}: {key} = ...")
            return [state]

        if isinstance(stmt, IndexAssignStmt):
            if state.obj_ids.get(stmt.target_name) == -1:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported mutation of aliased variable '{stmt.target_name}'",
                    location=stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=f"'{stmt.target_name}' has indirect/conditional alias identity; mutation cannot be verified soundly",
                )
                state.raised = "__UNSUPPORTED__"
                state.terminated = True
                return [state]
            target_val = state.env.get(stmt.target_name)
            if isinstance(target_val, _SymDict):
                try:
                    idx = self._eval_expr(stmt.index, state, emit_safety=True)
                    val = self._eval_expr(stmt.value, state, emit_safety=True)
                except UnsupportedSyntaxError as exc:
                    self.has_unsupported = True
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Unsupported dict assignment on '{stmt.target_name}'",
                        location=exc.location or stmt.location,
                        status=ObligationStatus.UNSUPPORTED,
                        reason=exc.message,
                    )
                    state.raised = "__UNSUPPORTED__"
                    state.terminated = True
                    return [state]
                if self._is_mutable_val(val):
                    self.has_unsupported = True
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Unsupported nested mutable store on '{stmt.target_name}'",
                        location=stmt.location,
                        status=ObligationStatus.UNSUPPORTED,
                        reason="Storing a mutable container inside a dict is not yet supported soundly",
                    )
                    state.raised = "__UNSUPPORTED__"
                    state.terminated = True
                    return [state]
                idx = py_bool_to_int(idx) if z3.is_bool(idx) else idx
                if target_val.is_empty_untyped:
                    k_sort, v_sort = idx.sort(), val.sort()
                    vals_arr = z3.Store(z3.Const(self._fresh("dict_vals"), z3.ArraySort(k_sort, v_sort)), idx, val)
                    present_arr = z3.Store(z3.K(k_sort, z3.BoolVal(False)), idx, z3.BoolVal(True))
                    self._store_mutable(
                        state,
                        stmt.target_name,
                        _SymDict(
                            vals=vals_arr,
                            present=present_arr,
                            size=z3.IntVal(1),
                            key_sort=k_sort,
                            val_sort=v_sort,
                            is_empty_untyped=False,
                        ),
                    )
                    return [state]
                if target_val.key_sort != idx.sort() or target_val.val_sort != val.sort():
                    self.has_unsupported = True
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Incompatible dict assignment on '{stmt.target_name}'",
                        location=stmt.location,
                        status=ObligationStatus.UNSUPPORTED,
                        reason=f"Cannot assign ({idx.sort()} -> {val.sort()}) into dict ({target_val.key_sort} -> {target_val.val_sort})",
                    )
                    state.raised = "__UNSUPPORTED__"
                    state.terminated = True
                    return [state]
                new_size = z3.If(z3.Select(target_val.present, idx), target_val.size, target_val.size + 1)
                new_dict = _SymDict(
                    vals=z3.Store(target_val.vals, idx, val),
                    present=z3.Store(target_val.present, idx, z3.BoolVal(True)),
                    size=new_size,
                    key_sort=target_val.key_sort,
                    val_sort=target_val.val_sort,
                    is_empty_untyped=False,
                )
                self._store_mutable(state, stmt.target_name, new_dict)
                return [state]
            # Model list/sequence element update via Z3 Concat/Extract
            seq = target_val
            if seq is None or not z3.is_seq(seq):
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported indexed assignment on '{stmt.target_name}'",
                    location=stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason="Indexed mutation is currently only supported on typed sequences",
                )
                state.terminated = True
                return [state]
            idx = self._eval_expr(stmt.index, state, emit_safety=True)
            val = self._eval_expr(stmt.value, state, emit_safety=True)
            if self._is_mutable_val(val):
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported nested mutable store on '{stmt.target_name}'",
                    location=stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason="Storing a mutable container inside another list is not yet supported soundly",
                )
                state.raised = "__UNSUPPORTED__"
                state.terminated = True
                return [state]
            length = z3.Length(seq)
            self._check_implication(
                state,
                py_index_in_bounds(idx, length),
                PropertyType.RUNTIME_SAFETY,
                f"Index assignment within bounds: {stmt.target_name}[{stmt.index.pretty()}]",
                stmt.location,
                f"IndexError on {stmt.target_name}[{stmt.index.pretty()}]",
            )
            norm = py_normalize_index(idx, length)
            prefix = z3.Extract(seq, z3.IntVal(0), norm)
            suffix = z3.Extract(seq, norm + 1, length - norm - 1)
            self._store_mutable(state, stmt.target_name, z3.Concat(prefix, z3.Unit(val), suffix))
            return [state]

        if isinstance(stmt, AugAssignStmt):
            cur = state.env.get(stmt.target)
            if cur is None:
                self._record_obligation(
                    prop_type=PropertyType.RUNTIME_SAFETY,
                    description=f"Variable '{stmt.target}' used before assignment",
                    location=stmt.location,
                    status=ObligationStatus.DISPROVEN,
                    reason=f"UnboundLocalError: {stmt.target}",
                )
                state.terminated = True
                return [state]
            bin_expr = BinOp(
                op=stmt.op,
                left=Var(name=stmt.target, location=stmt.location),
                right=stmt.value,
                location=stmt.location,
            )
            try:
                val = self._eval_expr(bin_expr, state, emit_safety=True)
            except UnsupportedSyntaxError as exc:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported augmented assignment '{stmt.target} {stmt.op}= ...'",
                    location=exc.location or stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )
                state.raised = "__UNSUPPORTED__"
                state.terminated = True
                return [state]
            is_mutable_list_iadd = (
                stmt.op == "+" and z3.is_seq(val) and not z3.is_string(val)
            )
            if is_mutable_list_iadd:
                if self._is_nested_mutable_seq(val):
                    self.has_unsupported = True
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Unsupported nested mutable '+=' on '{stmt.target}'",
                        location=stmt.location,
                        status=ObligationStatus.UNSUPPORTED,
                        reason="In-place '+=' with nested mutable containers is not yet supported soundly",
                    )
                    state.raised = "__UNSUPPORTED__"
                    state.terminated = True
                    return [state]
                if state.obj_ids.get(stmt.target) == -1:
                    self.has_unsupported = True
                    self._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Unsupported in-place '+=' on aliased variable '{stmt.target}'",
                        location=stmt.location,
                        status=ObligationStatus.UNSUPPORTED,
                        reason=f"'{stmt.target}' has indirect/conditional alias identity; in-place '+=' cannot be verified soundly",
                    )
                    state.raised = "__UNSUPPORTED__"
                    state.terminated = True
                    return [state]
                self._store_mutable(state, stmt.target, val)
            else:
                state.env[stmt.target] = val
            state.trace.append(f"line {stmt.location.line}: {stmt.target} {stmt.op}= ...")
            return [state]

        if isinstance(stmt, AssertStmt):
            try:
                cond = py_to_bool(self._eval_expr(stmt.condition, state, emit_safety=True))
            except UnsupportedSyntaxError as exc:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.ASSERTION,
                    description=f"Unsupported assertion expression: {stmt.condition.pretty()}",
                    location=exc.location or stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )
                return [state]
            label = stmt.message or stmt.condition.pretty()
            self._check_implication(
                state,
                cond,
                PropertyType.ASSERTION,
                f"Assertion holds: {label}",
                stmt.location,
                label,
            )
            state.path_conditions.append(cond)
            return [state]

        if isinstance(stmt, AssumeStmt):
            cond = py_to_bool(self._eval_expr(stmt.condition, state, emit_safety=False))
            state.path_conditions.append(cond)
            return [state]

        if isinstance(stmt, ExprStmt):
            # Ignore pure string literals / standalone method append handled via assignment
            if isinstance(stmt.expr, MethodCall) and stmt.expr.method_name == "append":
                if isinstance(stmt.expr.target, Var) and len(stmt.expr.args) == 1:
                    name = stmt.expr.target.name
                    seq = state.env.get(name)
                    if seq is not None and z3.is_seq(seq):
                        if state.obj_ids.get(name) == -1:
                            self.has_unsupported = True
                            self._record_obligation(
                                prop_type=PropertyType.POSTCONDITION,
                                description=f"Unsupported '.append()' on aliased variable '{name}'",
                                location=stmt.location,
                                status=ObligationStatus.UNSUPPORTED,
                                reason=f"'{name}' has indirect/conditional alias identity; mutation cannot be verified soundly",
                            )
                            state.raised = "__UNSUPPORTED__"
                            state.terminated = True
                            return [state]
                        val = self._eval_expr(stmt.expr.args[0], state, emit_safety=True)
                        if self._is_mutable_val(val):
                            self.has_unsupported = True
                            self._record_obligation(
                                prop_type=PropertyType.POSTCONDITION,
                                description=f"Unsupported nested mutable '.append()' on '{name}'",
                                location=stmt.location,
                                status=ObligationStatus.UNSUPPORTED,
                                reason="Appending a mutable container into another list is not yet supported soundly",
                            )
                            state.raised = "__UNSUPPORTED__"
                            state.terminated = True
                            return [state]
                        if seq.decl().name() == "seq.empty" and seq.sort().basis() != val.sort():
                            self._store_mutable(state, name, z3.Unit(val))
                            return [state]
                        if seq.sort().basis() != val.sort():
                            self.has_unsupported = True
                            self._record_obligation(
                                prop_type=PropertyType.POSTCONDITION,
                                description=f"Incompatible append on '{name}'",
                                location=stmt.location,
                                status=ObligationStatus.UNSUPPORTED,
                                reason=f"Cannot append {val.sort()} to {seq.sort()}",
                            )
                            state.raised = "__UNSUPPORTED__"
                            state.terminated = True
                            return [state]
                        self._store_mutable(state, name, z3.Concat(seq, z3.Unit(val)))
                        return [state]
            try:
                self._eval_expr(stmt.expr, state, emit_safety=True)
            except UnsupportedSyntaxError as exc:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description=f"Unsupported expression statement",
                    location=exc.location or stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )
            return [state]

        if isinstance(stmt, IfStmt):
            try:
                cond = py_to_bool(self._eval_expr(stmt.condition, state, emit_safety=True))
            except UnsupportedSyntaxError as exc:
                self.has_unsupported = True
                self._record_obligation(
                    prop_type=PropertyType.POSTCONDITION,
                    description="Unsupported branch condition",
                    location=exc.location or stmt.location,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )
                state.terminated = True
                return [state]

            results: list[SymbolicState] = []

            then_state = state.clone()
            then_state.path_conditions.append(cond)
            then_state.trace.append(f"line {stmt.location.line}: branch true ({stmt.condition.pretty()})")
            if self._is_path_feasible(then_state.path_conditions):
                results.extend(self._exec_block(stmt.then_body, then_state))

            else_state = state.clone()
            else_state.path_conditions.append(z3.Not(cond))
            else_state.trace.append(f"line {stmt.location.line}: branch false ({stmt.condition.pretty()})")
            if self._is_path_feasible(else_state.path_conditions):
                results.extend(self._exec_block(stmt.else_body, else_state))

            return results

        if isinstance(stmt, WhileStmt):
            self.has_loops = True
            if stmt.invariants:
                return self._exec_while_inductive(stmt, state)
            return self._exec_while_bounded(stmt, state)

        if isinstance(stmt, ForRangeStmt):
            self.has_loops = True
            return self._exec_for_range(stmt, state)

        self.has_unsupported = True
        self._record_obligation(
            prop_type=PropertyType.POSTCONDITION,
            description=f"Unhandled IR statement: {type(stmt).__name__}",
            location=stmt.location,
            status=ObligationStatus.UNSUPPORTED,
            reason=f"Statement {type(stmt).__name__} is not handled by symbolic engine",
        )
        state.terminated = True
        return [state]

    def _exec_while_inductive(
        self, stmt: WhileStmt, state: SymbolicState
    ) -> list[SymbolicState]:
        """Inductive verification of a while loop with user-supplied invariants."""
        # 1. Initialization: invariant holds at loop entry
        for inv in stmt.invariants:
            inv_z3 = py_to_bool(self._eval_expr(inv, state, emit_safety=False))
            self._check_implication(
                state,
                inv_z3,
                PropertyType.INVARIANT_INIT,
                f"Loop invariant holds on entry: {inv.pretty()}",
                stmt.location,
                f"Invariant initialization: {inv.pretty()}",
            )

        # 2. Havoc modified variables for arbitrary iteration
        modified = _collect_assigned_targets(stmt.body)
        iter_state = state.clone()
        iter_state.path_conditions = []
        for name in sorted(modified):
            existing = state.env.get(name)
            fresh = _fresh_like(self._fresh(name.replace(".", "_")), existing)
            iter_state.env[name] = fresh

        # Assume invariants and loop condition
        for inv in stmt.invariants:
            inv_z3 = py_to_bool(self._eval_expr(inv, iter_state, emit_safety=False))
            iter_state.path_conditions.append(inv_z3)
        cond_z3 = py_to_bool(self._eval_expr(stmt.condition, iter_state, emit_safety=True))
        iter_state.path_conditions.append(cond_z3)

        # Termination measure before body
        measures_before: list[tuple[IRExpr, Any]] = []
        for dec in stmt.decreases:
            m_val = self._eval_expr(dec, iter_state, emit_safety=False)
            measures_before.append((dec, m_val))
            self._check_implication(
                iter_state,
                m_val >= 0,
                PropertyType.TERMINATION_NON_NEGATIVE,
                f"Termination measure non-negative: {dec.pretty()} >= 0",
                stmt.location,
                f"{dec.pretty()} >= 0",
            )

        # 3. Execute body to verify preservation and termination
        body_exits = self._exec_block(stmt.body, iter_state)
        for ex in body_exits:
            if ex.terminated or ex.broke:
                continue
            for inv in stmt.invariants:
                inv_after = py_to_bool(self._eval_expr(inv, ex, emit_safety=False))
                self._check_implication(
                    ex,
                    inv_after,
                    PropertyType.INVARIANT_PRESERVATION,
                    f"Loop invariant preserved: {inv.pretty()}",
                    stmt.location,
                    f"Invariant preservation: {inv.pretty()}",
                )
            for dec, m_before in measures_before:
                m_after = self._eval_expr(dec, ex, emit_safety=False)
                self._check_implication(
                    ex,
                    m_after < m_before,
                    PropertyType.TERMINATION,
                    f"Termination measure strictly decreases: {dec.pretty()}",
                    stmt.location,
                    f"{dec.pretty()} strictly decreases",
                )

        if stmt.decreases:
            self.has_termination_proof = True

        # 4. Exit state: havoc'd vars satisfying invariants ∧ ¬cond
        exit_state = state.clone()
        for name in sorted(modified):
            existing = state.env.get(name)
            exit_state.env[name] = _fresh_like(self._fresh(f"{name.replace('.', '_')}_exit"), existing)
        for inv in stmt.invariants:
            exit_state.path_conditions.append(
                py_to_bool(self._eval_expr(inv, exit_state, emit_safety=False))
            )
        exit_cond = py_to_bool(self._eval_expr(stmt.condition, exit_state, emit_safety=False))
        exit_state.path_conditions.append(z3.Not(exit_cond))
        return [exit_state]

    def _exec_while_bounded(
        self, stmt: WhileStmt, state: SymbolicState
    ) -> list[SymbolicState]:
        """Bounded unrolling of a while loop (explicitly sets is_bounded = True)."""
        self.is_bounded = True
        exited: list[SymbolicState] = []
        active: list[SymbolicState] = [state]

        for _ in range(self.limits.max_loop_unroll):
            if not active:
                break
            next_active: list[SymbolicState] = []
            for st in active:
                cond = py_to_bool(self._eval_expr(stmt.condition, st, emit_safety=True))

                exit_st = st.clone()
                exit_st.path_conditions.append(z3.Not(cond))
                if self._is_path_feasible(exit_st.path_conditions):
                    exited.append(exit_st)

                body_st = st.clone()
                body_st.path_conditions.append(cond)
                if self._is_path_feasible(body_st.path_conditions):
                    after = self._exec_block(stmt.body, body_st)
                    for a in after:
                        if a.terminated:
                            exited.append(a)
                        elif a.broke:
                            a.broke = False
                            exited.append(a)
                        else:
                            a.continued = False
                            next_active.append(a)
            active = next_active

        # Check if any active state can still continue past the unroll bound
        for st in active:
            cond = py_to_bool(self._eval_expr(stmt.condition, st, emit_safety=False))
            if self._is_path_feasible([*st.path_conditions, cond]):
                self.is_bounded = True
            else:
                st.path_conditions.append(z3.Not(cond))
                exited.append(st)

        return exited

    def _exec_for_range(
        self, stmt: ForRangeStmt, state: SymbolicState
    ) -> list[SymbolicState]:
        """Lower `for i in range(start, stop, step)` into a structured WhileStmt."""
        start_val = self._eval_expr(stmt.start, state, emit_safety=True)
        stop_val = self._eval_expr(stmt.stop, state, emit_safety=True)
        step_val = self._eval_expr(stmt.step, state, emit_safety=True)

        # Reject zero step
        self._check_implication(
            state,
            step_val != 0,
            PropertyType.RUNTIME_SAFETY,
            "range() step must not be zero",
            stmt.location,
            "ValueError: range() arg 3 must not be zero",
        )

        idx_var = stmt.target
        state.env[idx_var] = start_val
        stop_name = self._fresh("stop")
        step_name = self._fresh("step")
        state.env[stop_name] = stop_val
        state.env[step_name] = step_val

        # Positive step assumption when step is constant positive
        is_const_neg = isinstance(stmt.step, Const) and isinstance(stmt.step.value, int) and stmt.step.value < 0
        cmp_op = ">" if is_const_neg else "<"
        while_stmt = WhileStmt(
            condition=Compare(
                left=Var(name=idx_var, location=stmt.location),
                ops=(cmp_op,),
                comparators=(Var(name=stop_name, location=stmt.location),),
                location=stmt.location,
            ),
            body=(
                *stmt.body,
                AugAssignStmt(
                    target=idx_var,
                    op="+",
                    value=Var(name=step_name, location=stmt.location),
                    location=stmt.location,
                ),
            ),
            invariants=stmt.invariants,
            decreases=stmt.decreases,
            location=stmt.location,
        )
        return self._exec_while_inductive(while_stmt, state) if stmt.invariants else self._exec_while_bounded(while_stmt, state)
