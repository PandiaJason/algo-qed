"""Contract specification data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from algo_qed.ir.expressions import IRExpr
from algo_qed.ir.locations import SourceLocation


@dataclass(frozen=True)
class ContractClause:
    """A single contract clause with original text and parsed IR expression."""

    kind: str  # "requires" | "ensures" | "invariant" | "decreases" | "modifies" | "raises"
    raw: str
    expr: IRExpr | None = None
    location: SourceLocation = field(default_factory=SourceLocation)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "raw": self.raw,
            "location": self.location.to_dict(),
        }


@dataclass
class ContractSpec:
    """Complete behavioural contract attached to a function or class."""

    requires: list[ContractClause] = field(default_factory=list)
    ensures: list[ContractClause] = field(default_factory=list)
    invariants: list[ContractClause] = field(default_factory=list)
    decreases: list[ContractClause] = field(default_factory=list)
    modifies: list[str] = field(default_factory=list)
    raises: list[str] = field(default_factory=list)

    def merge(self, other: ContractSpec) -> ContractSpec:
        return ContractSpec(
            requires=[*self.requires, *other.requires],
            ensures=[*self.ensures, *other.ensures],
            invariants=[*self.invariants, *other.invariants],
            decreases=[*self.decreases, *other.decreases],
            modifies=[*self.modifies, *other.modifies],
            raises=[*self.raises, *other.raises],
        )

    def has_clauses(self) -> bool:
        return bool(
            self.requires
            or self.ensures
            or self.invariants
            or self.decreases
            or self.modifies
            or self.raises
        )

    def canonical_text(self) -> str:
        """Deterministic text representation for hashing proof artifacts."""
        parts: list[str] = []
        for c in self.requires:
            parts.append(f"requires:{c.raw.strip()}")
        for c in self.ensures:
            parts.append(f"ensures:{c.raw.strip()}")
        for c in self.invariants:
            parts.append(f"invariant:{c.raw.strip()}")
        for c in self.decreases:
            parts.append(f"decreases:{c.raw.strip()}")
        for m in self.modifies:
            parts.append(f"modifies:{m.strip()}")
        for r in self.raises:
            parts.append(f"raises:{r.strip()}")
        return "\n".join(parts)
