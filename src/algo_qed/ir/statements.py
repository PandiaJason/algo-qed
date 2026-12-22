"""Universal typed IR statements, functions, classes, and modules."""

from __future__ import annotations

from dataclasses import dataclass, field

from algo_qed.ir.expressions import IRExpr
from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.types import IRType, UNKNOWN_TYPE


@dataclass(frozen=True)
class IRStmt:
    """Base class for all IR statements."""

    location: SourceLocation = field(default_factory=SourceLocation, kw_only=True)


@dataclass(frozen=True)
class AssignStmt(IRStmt):
    target: str  # variable name
    value: IRExpr
    annotation: IRType | None = None


@dataclass(frozen=True)
class FieldAssignStmt(IRStmt):
    target_obj: str
    field_name: str
    value: IRExpr


@dataclass(frozen=True)
class IndexAssignStmt(IRStmt):
    target_name: str
    index: IRExpr
    value: IRExpr


@dataclass(frozen=True)
class AugAssignStmt(IRStmt):
    target: str
    op: str  # "+", "-", "*", "//", "%", etc.
    value: IRExpr


@dataclass(frozen=True)
class IfStmt(IRStmt):
    condition: IRExpr
    then_body: tuple[IRStmt, ...]
    else_body: tuple[IRStmt, ...] = ()


@dataclass(frozen=True)
class WhileStmt(IRStmt):
    condition: IRExpr
    body: tuple[IRStmt, ...]
    invariants: tuple[IRExpr, ...] = ()
    decreases: tuple[IRExpr, ...] = ()
    else_body: tuple[IRStmt, ...] = ()


@dataclass(frozen=True)
class ForRangeStmt(IRStmt):
    """Structured loop over range(start, stop, step)."""

    target: str
    start: IRExpr
    stop: IRExpr
    step: IRExpr
    body: tuple[IRStmt, ...]
    invariants: tuple[IRExpr, ...] = ()
    decreases: tuple[IRExpr, ...] = ()


@dataclass(frozen=True)
class ReturnStmt(IRStmt):
    value: IRExpr | None = None


@dataclass(frozen=True)
class RaiseStmt(IRStmt):
    exc_type: str | None = None
    message: IRExpr | None = None


@dataclass(frozen=True)
class AssertStmt(IRStmt):
    condition: IRExpr
    message: str | None = None
    is_contract_assert: bool = False


@dataclass(frozen=True)
class AssumeStmt(IRStmt):
    condition: IRExpr


@dataclass(frozen=True)
class ExprStmt(IRStmt):
    expr: IRExpr


@dataclass(frozen=True)
class BreakStmt(IRStmt):
    pass


@dataclass(frozen=True)
class ContinueStmt(IRStmt):
    pass


@dataclass(frozen=True)
class PassStmt(IRStmt):
    pass


@dataclass(frozen=True)
class UnsupportedStmt(IRStmt):
    """Explicit marker for unsupported source syntax (never silently ignored)."""

    construct: str
    reason: str


@dataclass(frozen=True)
class Param:
    name: str
    ir_type: IRType = UNKNOWN_TYPE
    default: IRExpr | None = None
    location: SourceLocation = field(default_factory=SourceLocation)


@dataclass(frozen=True)
class FunctionContractIR:
    """Typed contract attached to a FunctionIR."""

    requires: tuple[tuple[str, IRExpr, SourceLocation], ...] = ()
    ensures: tuple[tuple[str, IRExpr, SourceLocation], ...] = ()
    invariants: tuple[tuple[str, IRExpr, SourceLocation], ...] = ()
    decreases: tuple[tuple[str, IRExpr, SourceLocation], ...] = ()
    modifies: tuple[str, ...] = ()
    raises: tuple[str, ...] = ()


@dataclass(frozen=True)
class FunctionIR:
    """Language-independent representation of a function/method."""

    name: str
    language: str  # "python", "go", "cpp"
    params: tuple[Param, ...]
    return_type: IRType
    body: tuple[IRStmt, ...]
    contract: FunctionContractIR = field(default_factory=FunctionContractIR)
    source: str = ""
    location: SourceLocation = field(default_factory=SourceLocation)
    class_name: str | None = None
    is_method: bool = False
    is_recursive: bool = False
    nested_functions: tuple[FunctionIR, ...] = ()


@dataclass(frozen=True)
class ClassIR:
    name: str
    language: str
    methods: tuple[FunctionIR, ...] = ()
    invariants: tuple[tuple[str, IRExpr, SourceLocation], ...] = ()
    location: SourceLocation = field(default_factory=SourceLocation)


@dataclass(frozen=True)
class ModuleIR:
    name: str
    language: str
    file_path: str
    functions: tuple[FunctionIR, ...] = ()
    classes: tuple[ClassIR, ...] = ()
    source: str = ""
