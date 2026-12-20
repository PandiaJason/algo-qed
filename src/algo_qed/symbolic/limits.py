"""Resource limits for symbolic execution and solver calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SymbolicLimits:
    """Configurable bounds preventing resource exhaustion.

    Hitting any limit ALWAYS yields INCONCLUSIVE (or BOUNDED_VERIFIED for
    explicitly bounded loop exploration) — never VERIFIED.
    """

    max_paths: int = 128
    max_loop_unroll: int = 16
    max_recursion_depth: int = 8
    solver_timeout_ms: int = 10_000
    max_memory_mb: int = 512
    float_mode: str = "real"  # "real" | "ieee754"
    overflow_mode: str = "auto"  # "auto" (C++=ub, Go=wrap) | "ub" | "wrap" | "strict"

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_paths": self.max_paths,
            "max_loop_unroll": self.max_loop_unroll,
            "max_recursion_depth": self.max_recursion_depth,
            "solver_timeout_ms": self.solver_timeout_ms,
            "max_memory_mb": self.max_memory_mb,
            "float_mode": self.float_mode,
            "overflow_mode": self.overflow_mode,
        }
