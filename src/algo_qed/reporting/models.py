"""Verification report models."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from algo_qed.counterexamples.model import Counterexample
from algo_qed.proofs.artifacts import ProofArtifact
from algo_qed.semantics.status import ObligationStatus, VerificationStatus

if TYPE_CHECKING:
    from algo_qed.verification.obligations import ProofObligation


@dataclass
class VerificationReport:
    """Structured result of verifying a single function or method."""

    function_name: str
    status: VerificationStatus
    language: str = "python"
    file_path: str = "<string>"
    line: int = 1
    precondition_status: ObligationStatus = ObligationStatus.PASS
    postcondition_status: ObligationStatus = ObligationStatus.SKIPPED
    runtime_safety_status: ObligationStatus = ObligationStatus.PROVEN
    termination_status: ObligationStatus = ObligationStatus.PROVEN
    invariant_status: ObligationStatus | None = None
    frame_status: ObligationStatus | None = None
    correctness_kind: str = "total"  # "total" | "partial" | "bounded"
    obligations: list[ProofObligation] = field(default_factory=list)
    counterexamples: list[Counterexample] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    bounds: dict[str, Any] = field(default_factory=dict)
    artifact: ProofArtifact | None = None
    error_message: str | None = None
    elapsed_ms: float = 0.0

    @property
    def is_verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED

    def to_dict(self) -> dict[str, Any]:
        return {
            "product": "ALGO(qed)",
            "function": self.function_name,
            "language": self.language,
            "file": self.file_path,
            "line": self.line,
            "status": self.status.value,
            "correctness_kind": self.correctness_kind,
            "summary": {
                "precondition_satisfiability": self.precondition_status.value,
                "postcondition": self.postcondition_status.value,
                "runtime_safety": self.runtime_safety_status.value,
                "termination": self.termination_status.value,
                "invariant": self.invariant_status.value if self.invariant_status else None,
                "frame": self.frame_status.value if self.frame_status else None,
            },
            "elapsed_ms": round(self.elapsed_ms, 3),
            "assumptions": self.assumptions,
            "bounds": self.bounds,
            "counterexamples": [c.to_dict() for c in self.counterexamples],
            "obligations": [o.to_dict() for o in self.obligations],
            "artifact": self.artifact.to_dict() if self.artifact else None,
            "error_message": self.error_message,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    def __str__(self) -> str:
        from algo_qed.reporting.formatter import format_report_text

        return format_report_text(self)
