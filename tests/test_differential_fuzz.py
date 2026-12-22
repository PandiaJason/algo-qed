"""Deterministic differential fuzzing: Z3 semantics vs actual Python execution.

Generates 200 randomized pure-integer + branching functions and checks that
ALGO(qed)'s Z3 verdict matches real Python execution every single time.
"""

import random

from algo_qed import VerificationStatus, verify_source


def test_differential_fuzz_200_random_functions():
    rng = random.Random(20261222)
    for idx in range(200):
        a = rng.randint(-50, 50)
        b = rng.randint(-50, 50)
        c = rng.randint(-10, 10)
        if b == 0:
            b = 3
        op = rng.choice(["+", "-", "*", "//", "%"])
        threshold = rng.randint(-20, 20)

        def py_fn(x: int, y: int) -> int:
            if x < threshold:
                return _apply(op, x, y) + c
            return _apply(op, y, x) - c

        expected = py_fn(a, b)
        src = f'''
# @requires x == {a}
# @requires y == {b}
# @ensures result == {expected}
def fuzz_{idx}(x: int, y: int) -> int:
    if x < {threshold}:
        return (x {op} y) + {c}
    return (y {op} x) - {c}
'''
        rep = verify_source(src, confirm_counterexamples=False)[0]
        assert rep.status == VerificationStatus.VERIFIED, (
            f"Mismatch on fuzz_{idx} (a={a}, b={b}, c={c}, op={op}, threshold={threshold}): {rep}"
        )

        # Negative check: off-by-one postcondition MUST be DISPROVEN
        bad_src = src.replace(f"result == {expected}", f"result == {expected + 1}")
        bad_rep = verify_source(bad_src, confirm_counterexamples=False)[0]
        assert bad_rep.status == VerificationStatus.DISPROVEN, (
            f"Soundness miss on mutated fuzz_{idx}: {bad_rep}"
        )


def _apply(op: str, x: int, y: int) -> int:
    if op == "+":
        return x + y
    if op == "-":
        return x - y
    if op == "*":
        return x * y
    if op == "//":
        return x // y
    return x % y


def test_module_level_constant_resolution():
    src = '''
ONE_SIXTH = 1.0 / 6.0
LIMIT = 100

# @requires x >= 0
# @ensures result == x + 100
def add_limit(x: int) -> int:
    return x + LIMIT

# @requires x >= 0
# @ensures result == x + 5
def shadowed_limit(x: int, LIMIT: int) -> int:
    return x + 5
'''
    reports = {r.function_name: r for r in verify_source(src)}
    assert reports["add_limit"].status == VerificationStatus.VERIFIED
    assert reports["shadowed_limit"].status == VerificationStatus.VERIFIED
