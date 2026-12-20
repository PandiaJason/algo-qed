"""Showcase: Realistic functions that pass happy-path unit tests, yet fail formal proof.

Run with:
    python examples/ai_bugs_tests_miss.py
    algo-qed verify examples/ai_bugs_tests_miss.py
"""

from __future__ import annotations

from algo_qed import ensures, requires, verify_file


@requires("capacity > 0")
@requires("0 <= size <= capacity")
@ensures("0 <= result <= capacity")
def cache_insert(size: int, capacity: int) -> int:
    """Looks fine in unit tests with size=2, capacity=5 -> returns 3."""
    return size + 1


@requires("depth >= 0")
@ensures("result >= 0")
def cd_parent(depth: int) -> int:
    """Looks fine in unit tests with depth=3 -> returns 2."""
    return depth - 1


@requires("total >= 0")
@requires("count >= 0")
@ensures("result >= 0")
def avg_floor(total: int, count: int) -> int:
    """Looks fine in unit tests with count=4 -> crashes on count=0."""
    return total // count


@requires("lo <= hi")
@ensures("lo <= result <= hi")
def clamp_typo(x: int, lo: int, hi: int) -> int:
    """Passes tests for x inside [lo, hi] and x > hi; subtle off-by-one when x < lo."""
    if x < lo:
        return lo - 1
    if x > hi:
        return hi
    return x


@requires("x >= 0")
@ensures("result >= 0")
def rare_backdoor(x: int) -> int:
    """Passes 1,000,000 random small tests; fails at x == 987654321012345."""
    if x == 987654321012345:
        return -1
    return x


@requires("len(s) >= 0")
@ensures("len(result) == 1")
def first_char(s: str) -> str:
    """Passes tests with non-empty strings; crashes with IndexError on ''."""
    return s[0]


def run_happy_path_tests() -> None:
    """All 6 functions pass these naive unit tests!"""
    assert cache_insert(2, 5) == 3
    assert cd_parent(3) == 2
    assert avg_floor(10, 4) == 2
    assert clamp_typo(5, 0, 10) == 5
    assert clamp_typo(15, 0, 10) == 10
    assert rare_backdoor(42) == 42
    assert first_char("hello") == "h"


if __name__ == "__main__":
    run_happy_path_tests()
    print("Happy-path unit tests: 7/7 PASSED ✓")
    print("Now asking ALGO(qed) to prove all 6 functions for ALL inputs...\n")
    reports = verify_file(__file__)
    for rep in reports:
        cex = rep.counterexamples[0].inputs if rep.counterexamples else {}
        print(f"  {rep.function_name:<16} -> {rep.status.value:<10} counterexample={cex}")
