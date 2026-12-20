"""Abstract language frontend interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from algo_qed.ir.statements import ModuleIR


class LanguageFrontend(ABC):
    """Base interface for all ALGO(qed) language frontends."""

    language: str

    @abstractmethod
    def parse_source(self, source: str, file_path: str = "<string>") -> ModuleIR:
        """Parse and translate source code into a typed universal ModuleIR.

        Must NEVER execute untrusted source code.
        """
