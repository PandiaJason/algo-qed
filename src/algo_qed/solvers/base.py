"""Abstract SMT solver backend interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from algo_qed.semantics.status import SolverStatus


@dataclass(frozen=True)
class SolverConfig:
    """Configuration for solver execution."""

    timeout_ms: int = 10_000
    memory_limit_mb: int = 512
    random_seed: int = 0
    produce_models: bool = True
    produce_proofs: bool = False


@dataclass(frozen=True)
class SolverResult:
    """Normalized outcome returned by an SMT backend."""

    status: SolverStatus
    model: dict[str, Any] = field(default_factory=dict)
    reason_unknown: str | None = None
    smtlib: str = ""
    elapsed_ms: float = 0.0
    solver_name: str = ""
    solver_version: str = ""
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "model": {k: _json_safe(v) for k, v in self.model.items()},
            "reason_unknown": self.reason_unknown,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "solver_name": self.solver_name,
            "solver_version": self.solver_version,
            "error_message": self.error_message,
        }


def _json_safe(value: Any) -> Any:
    if isinstance(value, (int, float, bool, str)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return repr(value)


class SolverBackend(ABC):
    """Abstract interface allowing Z3, cvc5, and future provers to plug in."""

    name: str

    @abstractmethod
    def version(self) -> str:
        """Return solver version string."""

    @abstractmethod
    def check_sat(
        self,
        assumptions: list[Any],
        config: SolverConfig | None = None,
        symbol_names: dict[str, Any] | None = None,
        export_smtlib: bool = False,
    ) -> SolverResult:
        """Check satisfiability of the conjunction of `assumptions`."""
