"""Proof obligation model for verification conditions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from algo_qed.counterexamples.model import Counterexample
from algo_qed.ir.locations import SourceLocation
from algo_qed.semantics.status import ObligationStatus, PropertyType, SolverStatus


@dataclass
class ProofObligation:
    """A single mathematical verification condition (VC)."""

    id: str
    property_type: PropertyType
    description: str
    location: SourceLocation = field(default_factory=SourceLocation)
    assumptions: list[str] = field(default_factory=list)
    formula: str = ""
    smtlib: str = ""
    solver_status: SolverStatus | None = None
    status: ObligationStatus = ObligationStatus.INCONCLUSIVE
    reason: str | None = None
    elapsed_ms: float = 0.0
    counterexample: Counterexample | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "property_type": self.property_type.value,
            "description": self.description,
            "location": self.location.to_dict(),
            "assumptions": self.assumptions,
            "formula": self.formula,
            "smtlib": self.smtlib,
            "solver_status": self.solver_status.value if self.solver_status else None,
            "status": self.status.value,
            "reason": self.reason,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "counterexample": self.counterexample.to_dict() if self.counterexample else None,
        }
