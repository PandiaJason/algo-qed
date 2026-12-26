"""Symbolic execution state representation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import z3


from algo_qed.ir.types import IRType


@dataclass
class SymbolicState:
    """Path-sensitive symbolic state during execution of a function."""

    env: dict[str, Any] = field(default_factory=dict)
    old_env: dict[str, Any] = field(default_factory=dict)
    var_types: dict[str, IRType] = field(default_factory=dict)
    obj_ids: dict[str, int] = field(default_factory=dict)
    path_conditions: list[z3.BoolRef] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    modified_fields: set[str] = field(default_factory=set)
    terminated: bool = False
    broke: bool = False
    continued: bool = False
    raised: str | None = None
    return_value: Any = None
    counter: int = 0

    def clone(self) -> SymbolicState:
        return SymbolicState(
            env=dict(self.env),
            old_env=dict(self.old_env),
            var_types=dict(self.var_types),
            obj_ids=dict(self.obj_ids),
            path_conditions=list(self.path_conditions),
            trace=list(self.trace),
            modified_fields=set(self.modified_fields),
            terminated=self.terminated,
            broke=self.broke,
            continued=self.continued,
            raised=self.raised,
            return_value=self.return_value,
            counter=self.counter,
        )

    def fresh_name(self, prefix: str) -> str:
        self.counter += 1
        return f"__sym_{prefix}_{self.counter}"
