"""Structured exception hierarchy for ALGO(qed)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from algo_qed.ir.locations import SourceLocation


class ALGOQedError(Exception):
    """Base exception for all ALGO(qed) errors."""

    def __init__(self, message: str, location: SourceLocation | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.location = location

    def __str__(self) -> str:
        if self.location is not None:
            return f"{self.location}: {self.message}"
        return self.message


class InvalidContractError(ALGOQedError):
    """Raised when a contract specification is malformed, unsafe, or invalid."""


class UnsupportedSyntaxError(ALGOQedError):
    """Raised when source syntax or language semantics are not supported."""


class SolverError(ALGOQedError):
    """Raised when the SMT solver backend encounters an internal failure."""


class BackendUnavailableError(ALGOQedError):
    """Raised when a requested solver backend or frontend is not installed/available."""


class SecurityError(ALGOQedError):
    """Raised when a security policy or sandbox constraint is violated."""


class ResourceLimitError(ALGOQedError):
    """Raised when symbolic execution or verification hits a configured limit."""
