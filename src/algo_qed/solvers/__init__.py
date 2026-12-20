"""Solver backend abstraction and registry."""

from algo_qed.diagnostics.errors import BackendUnavailableError
from algo_qed.solvers.base import SolverBackend, SolverConfig, SolverResult
from algo_qed.solvers.z3 import Z3Backend


def get_solver_backend(name: str = "z3", config: SolverConfig | None = None) -> SolverBackend:
    """Instantiate a solver backend by name."""
    lowered = name.strip().lower()
    if lowered == "z3":
        return Z3Backend(default_config=config)
    if lowered == "cvc5":
        from algo_qed.solvers.cvc5 import CVC5Backend

        return CVC5Backend()
    raise BackendUnavailableError(f"Unknown solver backend '{name}'. Supported: z3")


__all__ = [
    "SolverBackend",
    "SolverConfig",
    "SolverResult",
    "Z3Backend",
    "get_solver_backend",
]
