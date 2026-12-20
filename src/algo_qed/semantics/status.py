"""Verification status and property taxonomy for ALGO(qed)."""

from __future__ import annotations

from enum import Enum


class VerificationStatus(str, Enum):
    """Top-level verification outcome."""

    VERIFIED = "VERIFIED"
    DISPROVEN = "DISPROVEN"
    BOUNDED_VERIFIED = "BOUNDED_VERIFIED"
    INCONCLUSIVE = "INCONCLUSIVE"
    UNSUPPORTED = "UNSUPPORTED"
    INVALID_CONTRACT = "INVALID_CONTRACT"
    ERROR = "ERROR"

    @property
    def is_sound_pass(self) -> bool:
        """True only when fully verified without unverified bounds."""
        return self == VerificationStatus.VERIFIED

    @property
    def exit_code(self) -> int:
        """Deterministic CI/CD exit code."""
        return {
            VerificationStatus.VERIFIED: 0,
            VerificationStatus.BOUNDED_VERIFIED: 0,
            VerificationStatus.DISPROVEN: 1,
            VerificationStatus.INVALID_CONTRACT: 2,
            VerificationStatus.INCONCLUSIVE: 3,
            VerificationStatus.UNSUPPORTED: 4,
            VerificationStatus.ERROR: 5,
        }[self]


class ObligationStatus(str, Enum):
    """Outcome of an individual proof obligation."""

    PROVEN = "PROVEN"
    DISPROVEN = "DISPROVEN"
    PASS = "PASS"
    FAIL = "FAIL"
    BOUNDED = "BOUNDED"
    INCONCLUSIVE = "INCONCLUSIVE"
    UNSUPPORTED = "UNSUPPORTED"
    ERROR = "ERROR"
    SKIPPED = "SKIPPED"


class PropertyType(str, Enum):
    """Categories of mathematical proof obligations."""

    PRECONDITION_SAT = "precondition_satisfiability"
    POSTCONDITION = "postcondition"
    RUNTIME_SAFETY = "runtime_safety"
    ASSERTION = "assertion"
    INVARIANT_INIT = "invariant_initialization"
    INVARIANT_PRESERVATION = "invariant_preservation"
    TERMINATION = "termination"
    TERMINATION_NON_NEGATIVE = "termination_non_negative"
    CALL_PRECONDITION = "call_precondition"
    FRAME_CONDITION = "frame_condition"
    EXCEPTION_SAFETY = "exception_safety"


class SolverStatus(str, Enum):
    """Raw status reported by an SMT backend."""

    UNSAT = "UNSAT"
    SAT = "SAT"
    UNKNOWN = "UNKNOWN"
    ERROR = "ERROR"
