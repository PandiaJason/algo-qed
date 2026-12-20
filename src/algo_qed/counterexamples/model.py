"""Counterexample representation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from algo_qed.ir.locations import SourceLocation


@dataclass
class Counterexample:
    """Actionable counterexample demonstrating a contract or safety violation."""

    violated_contract: str
    inputs: dict[str, Any] = field(default_factory=dict)
    expected: Any = None
    actual: Any = None
    location: SourceLocation | None = None
    path_conditions: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    confirmed: bool = False
    reproduction_status: str = "ABSTRACT"  # "CONFIRMED" | "NOT_REPRODUCED" | "ABSTRACT" | "ERROR"
    reproduction_note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "violated_contract": self.violated_contract,
            "inputs": self.inputs,
            "expected": self.expected,
            "actual": self.actual,
            "location": self.location.to_dict() if self.location else None,
            "path_conditions": self.path_conditions,
            "trace": self.trace,
            "confirmed": self.confirmed,
            "reproduction_status": self.reproduction_status,
            "reproduction_note": self.reproduction_note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Counterexample:
        loc_data = data.get("location")
        return cls(
            violated_contract=str(data.get("violated_contract", "")),
            inputs=dict(data.get("inputs", {})),
            expected=data.get("expected"),
            actual=data.get("actual"),
            location=SourceLocation.from_dict(loc_data) if isinstance(loc_data, dict) else None,
            path_conditions=list(data.get("path_conditions", [])),
            trace=list(data.get("trace", [])),
            confirmed=bool(data.get("confirmed", False)),
            reproduction_status=str(data.get("reproduction_status", "ABSTRACT")),
            reproduction_note=data.get("reproduction_note"),
        )
