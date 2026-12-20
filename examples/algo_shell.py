"""ALGO(shell) formal verification examples.

Verifies path normalization invariants, token bounds, and virtual filesystem
depth tracking (both correct and intentionally buggy implementations).
"""

from algo_qed import ensures, requires


@requires("depth >= 0")
@ensures("result >= 0")
@ensures("result <= depth + 1")
def shell_cd_depth(depth: int, going_up: bool) -> int:
    """Virtual filesystem directory depth transition.

    Going up ('..') clamps at root depth 0; descending increments by 1.
    """
    if going_up:
        if depth > 0:
            return depth - 1
        return 0
    return depth + 1


@requires("depth >= 0")
@ensures("result >= 0")
def shell_cd_depth_buggy(depth: int, going_up: bool) -> int:
    """BUGGY: forgets to clamp at root depth 0 when going up."""
    if going_up:
        return depth - 1
    return depth + 1


@requires("len(path) >= 1")
@requires("path.startswith('/')")
@ensures("result.startswith('/')")
@ensures("len(result) >= len(path)")
def shell_ensure_root_path(path: str) -> str:
    """Preserves absolute root prefix for normalized paths."""
    return path


@requires("start >= 0")
@requires("end >= start")
@requires("end <= len(line)")
@ensures("len(result) == end - start")
def shell_token_slice(line: str, start: int, end: int) -> str:
    """Safe substring token extraction with exact length guarantee."""
    return line[start:end]
