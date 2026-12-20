"""ALGO(n) engineering workflow integration helpers.

Keeps formal verification cleanly separated from test execution and human
learning assessment:
    LEARN -> BUILD -> TEST -> VERIFY -> SUBMIT
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from algo_qed.reporting.models import VerificationReport
from algo_qed.semantics.status import VerificationStatus


@dataclass(frozen=True)
class GateOutcome:
    """Explicitly separates test-harness results from formal verification results."""

    tests_passed: bool
    verification_status: VerificationStatus
    formally_verified: bool
    bounded_only: bool
    learner_understanding_assessed: bool
    ready_for_verified_badge: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "tests_passed": self.tests_passed,
            "verification_status": self.verification_status.value,
            "formally_verified": self.formally_verified,
            "bounded_only": self.bounded_only,
            "learner_understanding_assessed": self.learner_understanding_assessed,
            "ready_for_verified_badge": self.ready_for_verified_badge,
        }


class VerificationGate:
    """Evaluates whether an ALGO(n) submission meets formal proof criteria.

    A passing test suite NEVER counts as formal verification.
    """

    @staticmethod
    def evaluate(
        report: VerificationReport,
        *,
        tests_passed: bool,
        learner_understanding_assessed: bool = False,
    ) -> GateOutcome:
        formally_verified = report.status == VerificationStatus.VERIFIED
        bounded_only = report.status == VerificationStatus.BOUNDED_VERIFIED
        return GateOutcome(
            tests_passed=tests_passed,
            verification_status=report.status,
            formally_verified=formally_verified,
            bounded_only=bounded_only,
            learner_understanding_assessed=learner_understanding_assessed,
            ready_for_verified_badge=tests_passed and formally_verified,
        )
