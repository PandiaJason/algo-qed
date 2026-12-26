"""Verification Condition Generator (VCG) for ALGO(qed)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import z3

from algo_qed.diagnostics.errors import ResourceLimitError, UnsupportedSyntaxError
from algo_qed.ir.statements import FunctionIR
from algo_qed.semantics.python_semantics import py_to_bool
from algo_qed.semantics.status import ObligationStatus, PropertyType, SolverStatus
from algo_qed.solvers.base import SolverBackend, SolverConfig
from algo_qed.symbolic.engine import SymbolicEngine, _make_symbol
from algo_qed.symbolic.limits import SymbolicLimits
from algo_qed.symbolic.state import SymbolicState
from algo_qed.verification.obligations import ProofObligation


@dataclass
class VCGResult:
    """Output of verification condition generation and solving for one function."""

    obligations: list[ProofObligation] = field(default_factory=list)
    is_bounded: bool = False
    has_loops: bool = False
    has_termination_proof: bool = False
    has_unsupported: bool = False
    vacuous_precondition: bool = False
    input_symbols: dict[str, Any] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    smtlib_bundle: str = ""


class VerificationConditionGenerator:
    """Generates and discharges proof obligations for a FunctionIR."""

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

    def verify_function(self, func: FunctionIR) -> VCGResult:
        engine = SymbolicEngine(
            solver=self.solver,
            limits=self.limits,
            known_functions=self.known_functions,
            export_smtlib=self.export_smtlib,
        )
        engine._current_func = func

        init_state = SymbolicState()
        mutable_params: list[str] = []
        for param in func.params:
            sym = _make_symbol(param.name, param.ir_type, float_mode=self.limits.float_mode)
            init_state.env[param.name] = sym
            init_state.old_env[param.name] = sym
            init_state.var_types[param.name] = param.ir_type
            engine.input_symbols[param.name] = sym
            if engine._is_mutable_val(sym):
                mutable_params.append(param.name)

        # In Python, two or more mutable parameters may alias at call sites (e.g. f(x, x)).
        # Conservatively taint them as unknown (-1) so in-place mutations fail loudly as UNSUPPORTED.
        if len(mutable_params) >= 2:
            for pname in mutable_params:
                init_state.obj_ids[pname] = -1

        # Translate preconditions and class/method invariants
        pre_formulas: list[z3.BoolRef] = []
        for raw_req, req_expr, req_loc in func.contract.requires:
            try:
                z3_req = py_to_bool(engine._eval_expr(req_expr, init_state, emit_safety=False))
                pre_formulas.append(z3_req)
                init_state.path_conditions.append(z3_req)
                engine.assumptions_text.append(f"requires: {raw_req}")
            except UnsupportedSyntaxError as exc:
                engine.has_unsupported = True
                engine._record_obligation(
                    prop_type=PropertyType.PRECONDITION_SAT,
                    description=f"Unsupported precondition: {raw_req}",
                    location=exc.location or req_loc,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )

        for raw_inv, inv_expr, inv_loc in func.contract.invariants:
            try:
                z3_inv = py_to_bool(engine._eval_expr(inv_expr, init_state, emit_safety=False))
                pre_formulas.append(z3_inv)
                init_state.path_conditions.append(z3_inv)
                engine.assumptions_text.append(f"invariant: {raw_inv}")
            except UnsupportedSyntaxError as exc:
                engine.has_unsupported = True
                engine._record_obligation(
                    prop_type=PropertyType.INVARIANT_INIT,
                    description=f"Unsupported invariant: {raw_inv}",
                    location=exc.location or inv_loc,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )

        # Save initial state snapshot for old(...) expressions
        init_state.old_env = dict(init_state.env)

        # 1. Precondition satisfiability (vacuity check)
        vacuous = False
        if pre_formulas:
            sat_res = self.solver.check_sat(
                pre_formulas,
                config=SolverConfig(
                    timeout_ms=self.limits.solver_timeout_ms,
                    memory_limit_mb=self.limits.max_memory_mb,
                ),
                symbol_names=engine.input_symbols,
                export_smtlib=self.export_smtlib,
            )
            if sat_res.status == SolverStatus.SAT:
                engine._record_obligation(
                    prop_type=PropertyType.PRECONDITION_SAT,
                    description="Precondition satisfiability",
                    location=func.location,
                    status=ObligationStatus.PASS,
                    solver_status=SolverStatus.SAT,
                    smtlib=sat_res.smtlib,
                    elapsed_ms=sat_res.elapsed_ms,
                )
            elif sat_res.status == SolverStatus.UNSAT:
                vacuous = True
                engine._record_obligation(
                    prop_type=PropertyType.PRECONDITION_SAT,
                    description="Precondition satisfiability (contradictory / vacuous)",
                    location=func.location,
                    status=ObligationStatus.FAIL,
                    reason="Preconditions are mutually contradictory (UNSAT); verification would be vacuous.",
                    solver_status=SolverStatus.UNSAT,
                    smtlib=sat_res.smtlib,
                    elapsed_ms=sat_res.elapsed_ms,
                )
            else:
                engine._record_obligation(
                    prop_type=PropertyType.PRECONDITION_SAT,
                    description="Precondition satisfiability",
                    location=func.location,
                    status=ObligationStatus.INCONCLUSIVE,
                    reason=sat_res.reason_unknown or sat_res.error_message,
                    solver_status=sat_res.status,
                    elapsed_ms=sat_res.elapsed_ms,
                )
        else:
            engine._record_obligation(
                prop_type=PropertyType.PRECONDITION_SAT,
                description="Precondition satisfiability (unconstrained)",
                location=func.location,
                status=ObligationStatus.PASS,
            )

        if vacuous:
            return VCGResult(
                obligations=engine.obligations,
                vacuous_precondition=True,
                input_symbols=engine.input_symbols,
                assumptions=engine.assumptions_text,
            )

        # 2. Check recursive termination measure non-negativity on entry
        if func.is_recursive and func.contract.decreases:
            raw_dec, dec_expr, dec_loc = func.contract.decreases[0]
            try:
                m_entry = engine._eval_expr(dec_expr, init_state, emit_safety=False)
                engine._check_implication(
                    init_state,
                    m_entry >= 0,
                    PropertyType.TERMINATION_NON_NEGATIVE,
                    f"Termination measure non-negative: {raw_dec} >= 0",
                    dec_loc,
                    f"{raw_dec} >= 0",
                )
                engine.has_termination_proof = True
            except UnsupportedSyntaxError as exc:
                engine.has_unsupported = True
                engine._record_obligation(
                    prop_type=PropertyType.TERMINATION_NON_NEGATIVE,
                    description=f"Unsupported termination measure: {raw_dec}",
                    location=exc.location or dec_loc,
                    status=ObligationStatus.UNSUPPORTED,
                    reason=exc.message,
                )

        # 3. Symbolic execution of the function body
        try:
            exit_states = engine._exec_block(func.body, init_state)
        except ResourceLimitError:
            exit_states = []

        # 4. Check postconditions, class invariants, and frame conditions on every normal exit
        for ex in exit_states:
            if ex.raised is not None:
                continue
            if ex.return_value is not None:
                ex.env["result"] = ex.return_value
                ex.var_types["result"] = func.return_type

            # Frame condition check (@modifies)
            if func.contract.modifies:
                allowed = set(func.contract.modifies)
                for mod_field in sorted(ex.modified_fields):
                    if mod_field not in allowed:
                        engine._record_obligation(
                            prop_type=PropertyType.FRAME_CONDITION,
                            description=f"Frame condition violated: '{mod_field}' modified without @modifies",
                            location=func.location,
                            status=ObligationStatus.DISPROVEN,
                            reason=f"Field '{mod_field}' is not listed in @modifies({', '.join(sorted(allowed))})",
                        )
                if all(m in allowed for m in ex.modified_fields):
                    engine._record_obligation(
                        prop_type=PropertyType.FRAME_CONDITION,
                        description=f"Frame condition preserved (@modifies)",
                        location=func.location,
                        status=ObligationStatus.PROVEN,
                    )

            # Postconditions
            for raw_ens, ens_expr, ens_loc in func.contract.ensures:
                try:
                    ens_z3 = py_to_bool(engine._eval_expr(ens_expr, ex, emit_safety=False))
                except UnsupportedSyntaxError as exc:
                    engine.has_unsupported = True
                    engine._record_obligation(
                        prop_type=PropertyType.POSTCONDITION,
                        description=f"Unsupported postcondition: {raw_ens}",
                        location=exc.location or ens_loc,
                        status=ObligationStatus.UNSUPPORTED,
                        reason=exc.message,
                    )
                    continue
                engine._check_implication(
                    ex,
                    ens_z3,
                    PropertyType.POSTCONDITION,
                    f"Postcondition: {raw_ens}",
                    ens_loc,
                    raw_ens,
                )

            # Class/method invariants preserved on exit
            for raw_inv, inv_expr, inv_loc in func.contract.invariants:
                try:
                    inv_z3 = py_to_bool(engine._eval_expr(inv_expr, ex, emit_safety=False))
                except UnsupportedSyntaxError as exc:
                    engine.has_unsupported = True
                    engine._record_obligation(
                        prop_type=PropertyType.INVARIANT_PRESERVATION,
                        description=f"Unsupported invariant: {raw_inv}",
                        location=exc.location or inv_loc,
                        status=ObligationStatus.UNSUPPORTED,
                        reason=exc.message,
                    )
                    continue
                engine._check_implication(
                    ex,
                    inv_z3,
                    PropertyType.INVARIANT_PRESERVATION,
                    f"Invariant preserved on exit: {raw_inv}",
                    inv_loc,
                    raw_inv,
                )

        # 5. Record termination obligation summary
        if not engine.has_loops and not func.is_recursive:
            if not engine.has_unsupported:
                engine._record_obligation(
                    prop_type=PropertyType.TERMINATION,
                    description="Loop-free non-recursive function always terminates",
                    location=func.location,
                    status=ObligationStatus.PROVEN,
                )
        elif engine.has_loops and not engine.has_termination_proof:
            if engine.is_bounded:
                engine._record_obligation(
                    prop_type=PropertyType.TERMINATION,
                    description=f"Loop explored up to bound ({self.limits.max_loop_unroll} iterations); termination not proven",
                    location=func.location,
                    status=ObligationStatus.BOUNDED,
                )
            else:
                engine._record_obligation(
                    prop_type=PropertyType.TERMINATION,
                    description="Loop has invariant but no @decreases measure (partial correctness only)",
                    location=func.location,
                    status=ObligationStatus.INCONCLUSIVE,
                )
        elif func.is_recursive and not func.contract.decreases:
            engine._record_obligation(
                prop_type=PropertyType.TERMINATION,
                description="Recursive function lacks @decreases termination measure",
                location=func.location,
                status=ObligationStatus.INCONCLUSIVE,
            )

        smtlib_bundle = ""
        if self.export_smtlib:
            chunks = [
                f"; Obligation: {ob.id} — {ob.description}\n{ob.smtlib}"
                for ob in engine.obligations
                if ob.smtlib
            ]
            smtlib_bundle = "\n\n".join(chunks)

        return VCGResult(
            obligations=engine.obligations,
            is_bounded=engine.is_bounded,
            has_loops=engine.has_loops,
            has_termination_proof=engine.has_termination_proof or (not engine.has_loops and not func.is_recursive),
            has_unsupported=engine.has_unsupported,
            vacuous_precondition=vacuous,
            input_symbols=engine.input_symbols,
            assumptions=engine.assumptions_text,
            smtlib_bundle=smtlib_bundle,
        )
