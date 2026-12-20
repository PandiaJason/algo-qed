"""Diagnostics and error definitions for ALGO(qed)."""

from algo_qed.diagnostics.errors import (
    ALGOQedError,
    BackendUnavailableError,
    InvalidContractError,
    ResourceLimitError,
    SecurityError,
    SolverError,
    UnsupportedSyntaxError,
)

__all__ = [
    "ALGOQedError",
    "BackendUnavailableError",
    "InvalidContractError",
    "ResourceLimitError",
    "SecurityError",
    "SolverError",
    "UnsupportedSyntaxError",
]
