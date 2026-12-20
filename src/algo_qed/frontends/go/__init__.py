"""Go frontend (Phase 3 — planned, not yet implemented)."""

from __future__ import annotations

from algo_qed.diagnostics.errors import UnsupportedSyntaxError
from algo_qed.frontends.base import LanguageFrontend
from algo_qed.ir.statements import ModuleIR


class GoFrontend(LanguageFrontend):
    """Explicit placeholder rejecting Go verification until Phase 3 is implemented."""

    language = "go"

    def parse_source(self, source: str, file_path: str = "<string>") -> ModuleIR:
        raise UnsupportedSyntaxError(
            "Go frontend is planned for Phase 3 and is not yet implemented."
        )
