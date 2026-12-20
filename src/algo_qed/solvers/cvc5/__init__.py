"""cvc5 solver backend (optional / planned)."""

from __future__ import annotations

from typing import Any

from algo_qed.diagnostics.errors import BackendUnavailableError
from algo_qed.solvers.base import SolverBackend, SolverConfig, SolverResult


class CVC5Backend(SolverBackend):
    """Explicit unavailability wrapper for cvc5 until optional cvc5 bindings are integrated."""

    name = "cvc5"

    def __init__(self) -> None:
        raise BackendUnavailableError(
            "The cvc5 backend is not yet integrated in ALGO(qed) 0.1.0. "
            "Use --solver z3 instead."
        )

    def version(self) -> str:
        raise BackendUnavailableError("cvc5 backend is unavailable")

    def check_sat(
        self,
        assumptions: list[Any],
        config: SolverConfig | None = None,
        symbol_names: dict[str, Any] | None = None,
        export_smtlib: bool = False,
    ) -> SolverResult:
        raise BackendUnavailableError("cvc5 backend is unavailable")
