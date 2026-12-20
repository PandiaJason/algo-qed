"""Minimal register-machine ISA, compiler, and Z3 translation validator.

Demonstrates real source-to-machine-code equivalence proofs (Phase 6 starter)
for a small, explicitly modeled 64-bit x86-64-style instruction subset:
    MOV, ADD, SUB, IMUL, NEG, CMP, JL, JLE, JG, JGE, JE, JNE, JMP, RET

This is a restricted research subset and does NOT claim full x86-64/ARM64 ABI
or memory-model verification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import z3

from algo_qed.ir.expressions import BinOp, Compare, Const, IRExpr, UnaryOp, Var
from algo_qed.ir.statements import AssignStmt, FunctionIR, IfStmt, ReturnStmt

BV64 = z3.BitVecSort(64)
REG_NAMES = ("rax", "rbx", "rcx", "rdx", "rdi", "rsi", "r8", "r9")
ARG_REGS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9")


@dataclass(frozen=True)
class Instruction:
    op: str
    dst: str = ""
    src: str | int = ""

    def format(self) -> str:
        if self.op == "RET":
            return "RET"
        if self.op.startswith("J"):
            return f"{self.op} {self.dst}"
        if self.op == "NEG":
            return f"NEG {self.dst}"
        return f"{self.op} {self.dst}, {self.src}"


@dataclass
class TranslationValidationResult:
    function_name: str
    equivalent: bool
    status: str  # "EQUIVALENT" | "DIVERGENT" | "UNKNOWN" | "UNSUPPORTED"
    instructions: list[Instruction] = field(default_factory=list)
    counterexample: dict[str, int] = field(default_factory=dict)
    source_value: int | None = None
    machine_value: int | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "function": self.function_name,
            "status": self.status,
            "equivalent": self.equivalent,
            "instruction_count": len(self.instructions),
            "instructions": [i.format() for i in self.instructions],
            "counterexample": self.counterexample,
            "source_value": self.source_value,
            "machine_value": self.machine_value,
            "reason": self.reason,
        }


def _bv64_val(x: int) -> z3.BitVecRef:
    return z3.BitVecVal(x, 64)


def _eval_source_bv64(expr: IRExpr, env: dict[str, z3.BitVecRef]) -> z3.BitVecRef:
    if isinstance(expr, Const) and isinstance(expr.value, int) and not isinstance(expr.value, bool):
        return _bv64_val(expr.value)
    if isinstance(expr, Var):
        if expr.name not in env:
            raise ValueError(f"Unknown variable '{expr.name}'")
        return env[expr.name]
    if isinstance(expr, UnaryOp):
        v = _eval_source_bv64(expr.operand, env)
        if expr.op == "-":
            return -v
        if expr.op == "+":
            return v
        raise ValueError(f"Unsupported unary op '{expr.op}'")
    if isinstance(expr, BinOp):
        l = _eval_source_bv64(expr.left, env)
        r = _eval_source_bv64(expr.right, env)
        if expr.op == "+":
            return l + r
        if expr.op == "-":
            return l - r
        if expr.op == "*":
            return l * r
        raise ValueError(f"Unsupported binary op '{expr.op}' in machine subset")
    raise ValueError(f"Unsupported source expression '{type(expr).__name__}' in machine subset")


def _eval_source_cond(expr: IRExpr, env: dict[str, z3.BitVecRef]) -> z3.BoolRef:
    if isinstance(expr, Compare) and len(expr.ops) == 1:
        l = _eval_source_bv64(expr.left, env)
        r = _eval_source_bv64(expr.comparators[0], env)
        op = expr.ops[0]
        if op == "==":
            return l == r
        if op == "!=":
            return l != r
        if op == "<":
            return l < r  # Z3 BitVec < is signed!
        if op == "<=":
            return l <= r
        if op == ">":
            return l > r
        if op == ">=":
            return l >= r
    raise ValueError(f"Unsupported condition '{expr.pretty()}' in machine subset")


def _exec_source_bv64(stmts: tuple[Any, ...], env: dict[str, z3.BitVecRef]) -> z3.BitVecRef:
    local = dict(env)
    for st in stmts:
        if isinstance(st, AssignStmt):
            local[st.target] = _eval_source_bv64(st.value, local)
        elif isinstance(st, ReturnStmt) and st.value is not None:
            return _eval_source_bv64(st.value, local)
        elif isinstance(st, IfStmt):
            cond = _eval_source_cond(st.condition, local)
            then_v = _exec_source_bv64(st.then_body, local)
            if st.else_body:
                else_v = _exec_source_bv64(st.else_body, local)
                return z3.If(cond, then_v, else_v)
            raise ValueError("If without else requires fallthrough return support")
        else:
            raise ValueError(f"Unsupported statement '{type(st).__name__}' in machine subset")
    raise ValueError("Function did not end with a return statement")


def compile_ir_to_asm(func: FunctionIR) -> list[Instruction]:
    """Compile a supported pure-integer FunctionIR into our minimal 64-bit register ISA."""
    if len(func.params) > len(ARG_REGS):
        raise ValueError(f"At most {len(ARG_REGS)} parameters supported in machine subset")

    var_reg: dict[str, str] = {p.name: ARG_REGS[i] for i, p in enumerate(func.params)}
    free_regs = ["rax", "rbx", "r8", "r9"]
    next_temp = [0]
    code: list[Instruction] = []
    label_seq = [0]

    def new_label(prefix: str) -> str:
        label_seq[0] += 1
        return f".L_{prefix}_{label_seq[0]}"

    def emit_expr(expr: IRExpr, target_reg: str) -> None:
        if isinstance(expr, Const) and isinstance(expr.value, int) and not isinstance(expr.value, bool):
            code.append(Instruction("MOV", target_reg, expr.value))
            return
        if isinstance(expr, Var):
            src_r = var_reg[expr.name]
            if src_r != target_reg:
                code.append(Instruction("MOV", target_reg, src_r))
            return
        if isinstance(expr, UnaryOp) and expr.op == "-":
            emit_expr(expr.operand, target_reg)
            code.append(Instruction("NEG", target_reg))
            return
        if isinstance(expr, BinOp) and expr.op in ("+", "-", "*"):
            op_map = {"+": "ADD", "-": "SUB", "*": "IMUL"}
            emit_expr(expr.left, target_reg)
            tmp = free_regs[1 + (next_temp[0] % (len(free_regs) - 1))]
            next_temp[0] += 1
            emit_expr(expr.right, tmp)
            code.append(Instruction(op_map[expr.op], target_reg, tmp))
            return
        raise ValueError(f"Cannot compile expression '{expr.pretty()}' to machine subset")

    def emit_stmts(stmts: tuple[Any, ...]) -> None:
        for st in stmts:
            if isinstance(st, AssignStmt):
                if st.target not in var_reg:
                    var_reg[st.target] = free_regs[1 + (len(var_reg) % (len(free_regs) - 1))]
                emit_expr(st.value, var_reg[st.target])
            elif isinstance(st, ReturnStmt) and st.value is not None:
                emit_expr(st.value, "rax")
                code.append(Instruction("RET"))
            elif isinstance(st, IfStmt) and st.else_body:
                if not isinstance(st.condition, Compare) or len(st.condition.ops) != 1:
                    raise ValueError("Unsupported branch condition")
                j_map = {"==": "JE", "!=": "JNE", "<": "JL", "<=": "JLE", ">": "JG", ">=": "JGE"}
                jop = j_map.get(st.condition.ops[0])
                if jop is None:
                    raise ValueError(f"Unsupported compare op '{st.condition.ops[0]}'")
                emit_expr(st.condition.left, "r8")
                emit_expr(st.condition.comparators[0], "r9")
                code.append(Instruction("CMP", "r8", "r9"))
                l_then = new_label("then")
                l_end = new_label("end")
                code.append(Instruction(jop, l_then))
                emit_stmts(st.else_body)
                code.append(Instruction("JMP", l_end))
                code.append(Instruction("LABEL", l_then))
                emit_stmts(st.then_body)
                code.append(Instruction("LABEL", l_end))
            else:
                raise ValueError(f"Cannot compile statement '{type(st).__name__}'")

    emit_stmts(func.body)
    return code


def exec_asm_bv64(
    instructions: list[Instruction],
    initial_regs: dict[str, z3.BitVecRef],
) -> z3.BitVecRef:
    """Symbolically execute the minimal 64-bit register machine and return `rax`."""
    labels: dict[str, int] = {
        ins.dst: idx for idx, ins in enumerate(instructions) if ins.op == "LABEL"
    }

    def run(
        pc: int,
        regs: dict[str, z3.BitVecRef],
        cmp_pair: tuple[z3.BitVecRef, z3.BitVecRef] | None,
        steps: int,
    ) -> z3.BitVecRef:
        if steps > 128:
            raise ValueError("Exceeded symbolic machine step limit")
        if pc >= len(instructions):
            return regs["rax"]

        ins = instructions[pc]
        if ins.op == "LABEL":
            return run(pc + 1, regs, cmp_pair, steps + 1)
        if ins.op == "RET":
            return regs["rax"]
        if ins.op == "MOV":
            new_regs = dict(regs)
            val = _bv64_val(ins.src) if isinstance(ins.src, int) else regs[ins.src]
            new_regs[ins.dst] = val
            return run(pc + 1, new_regs, cmp_pair, steps + 1)
        if ins.op == "NEG":
            new_regs = dict(regs)
            new_regs[ins.dst] = -regs[ins.dst]
            return run(pc + 1, new_regs, cmp_pair, steps + 1)
        if ins.op in ("ADD", "SUB", "IMUL"):
            new_regs = dict(regs)
            rhs = _bv64_val(ins.src) if isinstance(ins.src, int) else regs[ins.src]
            lhs = regs[ins.dst]
            if ins.op == "ADD":
                new_regs[ins.dst] = lhs + rhs
            elif ins.op == "SUB":
                new_regs[ins.dst] = lhs - rhs
            else:
                new_regs[ins.dst] = lhs * rhs
            return run(pc + 1, new_regs, cmp_pair, steps + 1)
        if ins.op == "CMP":
            lhs = regs[ins.dst]
            rhs = _bv64_val(ins.src) if isinstance(ins.src, int) else regs[ins.src]
            return run(pc + 1, regs, (lhs, rhs), steps + 1)
        if ins.op == "JMP":
            return run(labels[ins.dst], regs, cmp_pair, steps + 1)
        if ins.op in ("JE", "JNE", "JL", "JLE", "JG", "JGE"):
            if cmp_pair is None:
                raise ValueError("Conditional jump without preceding CMP")
            a, b = cmp_pair
            cond = {
                "JE": a == b,
                "JNE": a != b,
                "JL": a < b,
                "JLE": a <= b,
                "JG": a > b,
                "JGE": a >= b,
            }[ins.op]
            taken = run(labels[ins.dst], regs, cmp_pair, steps + 1)
            not_taken = run(pc + 1, regs, cmp_pair, steps + 1)
            return z3.If(cond, taken, not_taken)
        raise ValueError(f"Unsupported machine opcode '{ins.op}'")

    return run(0, dict(initial_regs), None, 0)


def validate_translation(
    func: FunctionIR,
    instructions: list[Instruction] | None = None,
    timeout_ms: int = 5_000,
) -> TranslationValidationResult:
    """Prove via Z3 that `instructions` compute the exact same 64-bit result as `func` for all inputs."""
    try:
        asm = instructions if instructions is not None else compile_ir_to_asm(func)
        src_env: dict[str, z3.BitVecRef] = {}
        regs: dict[str, z3.BitVecRef] = {r: _bv64_val(0) for r in REG_NAMES}
        for i, param in enumerate(func.params):
            sym = z3.BitVec(param.name, 64)
            src_env[param.name] = sym
            regs[ARG_REGS[i]] = sym

        src_out = _exec_source_bv64(func.body, src_env)
        asm_out = exec_asm_bv64(asm, regs)
    except ValueError as exc:
        return TranslationValidationResult(
            function_name=func.name,
            equivalent=False,
            status="UNSUPPORTED",
            reason=str(exc),
        )

    solver = z3.Solver()
    solver.set("timeout", int(timeout_ms))
    solver.add(src_out != asm_out)
    res = solver.check()

    if res == z3.unsat:
        return TranslationValidationResult(
            function_name=func.name,
            equivalent=True,
            status="EQUIVALENT",
            instructions=asm,
        )
    if res == z3.sat:
        model = solver.model()
        cex: dict[str, int] = {}
        for param in func.params:
            val = model.eval(src_env[param.name], model_completion=True)
            cex[param.name] = val.as_signed_long()
        sv = model.eval(src_out, model_completion=True).as_signed_long()
        mv = model.eval(asm_out, model_completion=True).as_signed_long()
        return TranslationValidationResult(
            function_name=func.name,
            equivalent=False,
            status="DIVERGENT",
            instructions=asm,
            counterexample=cex,
            source_value=sv,
            machine_value=mv,
            reason="Machine code disagrees with source semantics on concrete input",
        )
    return TranslationValidationResult(
        function_name=func.name,
        equivalent=False,
        status="UNKNOWN",
        instructions=asm,
        reason=solver.reason_unknown(),
    )
