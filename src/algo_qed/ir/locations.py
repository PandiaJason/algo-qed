"""Source location metadata preserved across the IR and diagnostics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """Exact source code span for diagnostics, proof obligations, and counterexamples."""

    file: str = "<string>"
    line: int = 1
    col: int = 0
    end_line: int | None = None
    end_col: int | None = None

    def format_short(self) -> str:
        return f"{self.file}:{self.line}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "col": self.col,
            "end_line": self.end_line,
            "end_col": self.end_col,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceLocation:
        return cls(
            file=data.get("file", "<string>"),
            line=int(data.get("line", 1)),
            col=int(data.get("col", 0)),
            end_line=data.get("end_line"),
            end_col=data.get("end_col"),
        )

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.col}"
