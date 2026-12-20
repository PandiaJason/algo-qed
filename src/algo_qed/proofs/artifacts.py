"""Machine-readable proof artifact generation for reproducible verification."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from algo_qed.__version__ import __version__


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class ProofArtifact:
    """Reproducible verification artifact for a single function."""

    function_name: str
    language: str
    source_hash: str
    spec_hash: str
    engine_version: str = __version__
    solver_name: str = "z3"
    solver_version: str = ""
    semantic_model: str = "python-arbitrary-precision-int-v1"
    status: str = ""
    partial_or_total: str = "total"
    bounds: dict[str, Any] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    obligations: list[dict[str, Any]] = field(default_factory=list)
    smtlib: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    independently_checked: bool = False  # Always False until an external checker verifies it

    def to_dict(self) -> dict[str, Any]:
        return {
            "product": "ALGO(qed)",
            "function": self.function_name,
            "language": self.language,
            "source_hash": self.source_hash,
            "spec_hash": self.spec_hash,
            "engine_version": self.engine_version,
            "solver_name": self.solver_name,
            "solver_version": self.solver_version,
            "semantic_model": self.semantic_model,
            "status": self.status,
            "correctness_kind": self.partial_or_total,
            "bounds": self.bounds,
            "assumptions": self.assumptions,
            "obligations": self.obligations,
            "smtlib": self.smtlib,
            "timestamp": self.timestamp,
            "independently_checked": self.independently_checked,
        }

    def save_json(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return out
