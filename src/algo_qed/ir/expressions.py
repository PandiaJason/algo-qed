"""Universal typed IR expression nodes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.types import IRType, UNKNOWN_TYPE


@dataclass(frozen=True)
class IRExpr:
    """Base class for all IR expressions."""

    location: SourceLocation = field(default_factory=SourceLocation, kw_only=True)
    ir_type: IRType = field(default=UNKNOWN_TYPE, kw_only=True)

    def pretty(self) -> str:
        return repr(self)


@dataclass(frozen=True)
class Var(IRExpr):
    name: str

    def pretty(self) -> str:
        return self.name


@dataclass(frozen=True)
class Const(IRExpr):
    value: int | bool | float | str | None

    def pretty(self) -> str:
        return repr(self.value)


@dataclass(frozen=True)
class UnaryOp(IRExpr):
    op: str  # "-", "+", "not", "~"
    operand: IRExpr

    def pretty(self) -> str:
        if self.op == "not":
            return f"(not {self.operand.pretty()})"
        return f"({self.op}{self.operand.pretty()})"


@dataclass(frozen=True)
class BinOp(IRExpr):
    op: str  # "+", "-", "*", "//", "/", "%", "**", "&", "|", "^", "<<", ">>"
    left: IRExpr
    right: IRExpr

    def pretty(self) -> str:
        return f"({self.left.pretty()} {self.op} {self.right.pretty()})"


@dataclass(frozen=True)
class BoolOp(IRExpr):
    op: str  # "and", "or"
    values: tuple[IRExpr, ...]

    def pretty(self) -> str:
        return f"({f' {self.op} '.join(v.pretty() for v in self.values)})"


@dataclass(frozen=True)
class Compare(IRExpr):
    """Chained comparison: left op0 comparators[0] op1 comparators[1] ..."""

    left: IRExpr
    ops: tuple[str, ...]  # "==", "!=", "<", "<=", ">", ">=", "in", "not in", "is", "is not"
    comparators: tuple[IRExpr, ...]

    def pretty(self) -> str:
        parts = [self.left.pretty()]
        for op, comp in zip(self.ops, self.comparators):
            parts.append(op)
            parts.append(comp.pretty())
        return f"({' '.join(parts)})"


@dataclass(frozen=True)
class IfExpr(IRExpr):
    condition: IRExpr
    then_expr: IRExpr
    else_expr: IRExpr

    def pretty(self) -> str:
        return f"({self.then_expr.pretty()} if {self.condition.pretty()} else {self.else_expr.pretty()})"


@dataclass(frozen=True)
class Old(IRExpr):
    """Pre-state reference in postconditions: old(expr)."""

    expr: IRExpr

    def pretty(self) -> str:
        return f"old({self.expr.pretty()})"


@dataclass(frozen=True)
class Quantifier(IRExpr):
    """First-order quantifier: forall/exists over typed variables."""

    kind: str  # "forall" | "exists"
    variables: tuple[tuple[str, IRType], ...]
    body: IRExpr

    def pretty(self) -> str:
        vars_str = ", ".join(f"{n}: {t}" for n, t in self.variables)
        return f"{self.kind}({vars_str}, {self.body.pretty()})"


@dataclass(frozen=True)
class Implies(IRExpr):
    """Logical implication: antecedent => consequent."""

    antecedent: IRExpr
    consequent: IRExpr

    def pretty(self) -> str:
        return f"({self.antecedent.pretty()} ==> {self.consequent.pretty()})"


@dataclass(frozen=True)
class Call(IRExpr):
    func_name: str
    args: tuple[IRExpr, ...] = ()
    kwargs: tuple[tuple[str, IRExpr], ...] = ()

    def pretty(self) -> str:
        parts = [a.pretty() for a in self.args]
        parts.extend(f"{k}={v.pretty()}" for k, v in self.kwargs)
        return f"{self.func_name}({', '.join(parts)})"


@dataclass(frozen=True)
class FieldAccess(IRExpr):
    target: IRExpr
    field_name: str

    def pretty(self) -> str:
        return f"{self.target.pretty()}.{self.field_name}"


@dataclass(frozen=True)
class MethodCall(IRExpr):
    target: IRExpr
    method_name: str
    args: tuple[IRExpr, ...] = ()

    def pretty(self) -> str:
        return f"{self.target.pretty()}.{self.method_name}({', '.join(a.pretty() for a in self.args)})"


@dataclass(frozen=True)
class Index(IRExpr):
    target: IRExpr
    index: IRExpr

    def pretty(self) -> str:
        return f"{self.target.pretty()}[{self.index.pretty()}]"


@dataclass(frozen=True)
class Slice(IRExpr):
    target: IRExpr
    lower: IRExpr | None = None
    upper: IRExpr | None = None
    step: IRExpr | None = None

    def pretty(self) -> str:
        lo = self.lower.pretty() if self.lower is not None else ""
        hi = self.upper.pretty() if self.upper is not None else ""
        if self.step is not None:
            return f"{self.target.pretty()}[{lo}:{hi}:{self.step.pretty()}]"
        return f"{self.target.pretty()}[{lo}:{hi}]"


@dataclass(frozen=True)
class ListLit(IRExpr):
    elements: tuple[IRExpr, ...] = ()

    def pretty(self) -> str:
        return f"[{', '.join(e.pretty() for e in self.elements)}]"


@dataclass(frozen=True)
class TupleLit(IRExpr):
    elements: tuple[IRExpr, ...] = ()

    def pretty(self) -> str:
        if len(self.elements) == 1:
            return f"({self.elements[0].pretty()},)"
        return f"({', '.join(e.pretty() for e in self.elements)})"


@dataclass(frozen=True)
class DictLit(IRExpr):
    keys: tuple[IRExpr, ...] = ()
    values: tuple[IRExpr, ...] = ()

    def pretty(self) -> str:
        pairs = [f"{k.pretty()}: {v.pretty()}" for k, v in zip(self.keys, self.values)]
        return "{" + ", ".join(pairs) + "}"


@dataclass(frozen=True)
class SetLit(IRExpr):
    elements: tuple[IRExpr, ...] = ()

    def pretty(self) -> str:
        if not self.elements:
            return "set()"
        return "{" + ", ".join(e.pretty() for e in self.elements) + "}"


def collect_free_vars(expr: IRExpr, bound: frozenset[str] = frozenset()) -> set[str]:
    """Collect free variable names referenced in an IR expression."""
    if isinstance(expr, Var):
        return set() if expr.name in bound else {expr.name}
    if isinstance(expr, Const):
        return set()
    if isinstance(expr, UnaryOp):
        return collect_free_vars(expr.operand, bound)
    if isinstance(expr, BinOp):
        return collect_free_vars(expr.left, bound) | collect_free_vars(expr.right, bound)
    if isinstance(expr, BoolOp):
        out: set[str] = set()
        for v in expr.values:
            out |= collect_free_vars(v, bound)
        return out
    if isinstance(expr, Compare):
        out = collect_free_vars(expr.left, bound)
        for c in expr.comparators:
            out |= collect_free_vars(c, bound)
        return out
    if isinstance(expr, IfExpr):
        return (
            collect_free_vars(expr.condition, bound)
            | collect_free_vars(expr.then_expr, bound)
            | collect_free_vars(expr.else_expr, bound)
        )
    if isinstance(expr, Old):
        return collect_free_vars(expr.expr, bound)
    if isinstance(expr, Quantifier):
        new_bound = bound | {n for n, _ in expr.variables}
        return collect_free_vars(expr.body, new_bound)
    if isinstance(expr, Implies):
        return collect_free_vars(expr.antecedent, bound) | collect_free_vars(expr.consequent, bound)
    if isinstance(expr, Call):
        out = set()
        for a in expr.args:
            out |= collect_free_vars(a, bound)
        for _, v in expr.kwargs:
            out |= collect_free_vars(v, bound)
        return out
    if isinstance(expr, FieldAccess):
        return collect_free_vars(expr.target, bound)
    if isinstance(expr, MethodCall):
        out = collect_free_vars(expr.target, bound)
        for a in expr.args:
            out |= collect_free_vars(a, bound)
        return out
    if isinstance(expr, Index):
        return collect_free_vars(expr.target, bound) | collect_free_vars(expr.index, bound)
    if isinstance(expr, Slice):
        out = collect_free_vars(expr.target, bound)
        if expr.lower is not None:
            out |= collect_free_vars(expr.lower, bound)
        if expr.upper is not None:
            out |= collect_free_vars(expr.upper, bound)
        if expr.step is not None:
            out |= collect_free_vars(expr.step, bound)
        return out
    if isinstance(expr, (ListLit, TupleLit, SetLit)):
        out = set()
        for e in expr.elements:
            out |= collect_free_vars(e, bound)
        return out
    if isinstance(expr, DictLit):
        out = set()
        for k in expr.keys:
            out |= collect_free_vars(k, bound)
        for v in expr.values:
            out |= collect_free_vars(v, bound)
        return out
    return set()
