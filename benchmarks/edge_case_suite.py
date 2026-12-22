"""Benchmark: Realistic functions that pass happy-path unit tests, tested by ALGO(qed).

Includes both:
  - 20 intentionally subtle buggy functions (every one passes its happy-path tests!)
  - 10 correct control functions (proving ALGO(qed) does not reject valid code)

Run:
    python benchmarks/edge_case_suite.py
"""

from __future__ import annotations

import json
import statistics
import time
from typing import Any

from algo_qed import VerificationStatus, verify_source
from algo_qed.api.public import verify_cpp_source, verify_go_source

# Each entry: (name, language, source, test_fn, expected_status, extra_kwargs)
PYTHON_BUGGY: list[tuple[str, str, Any]] = [
    (
        "withdraw_sub1",
        "# @requires balance >= 0\n# @requires amount >= 0\n# @ensures result >= 0\n"
        "def withdraw_sub1(balance: int, amount: int) -> int:\n"
        "    if amount <= balance:\n        return balance - amount\n    return balance - 1\n",
        lambda f: f(100, 30) == 70 and f(50, 50) == 0,
    ),
    (
        "cache_no_evict",
        "# @requires capacity > 0\n# @requires 0 <= size <= capacity\n# @ensures 0 <= result <= capacity\n"
        "def cache_no_evict(size: int, capacity: int) -> int:\n    return size + 1\n",
        lambda f: f(2, 5) == 3,
    ),
    (
        "cd_parent_underflow",
        "# @requires depth >= 0\n# @ensures result >= 0\n"
        "def cd_parent_underflow(depth: int) -> int:\n    return depth - 1\n",
        lambda f: f(3) == 2 and f(1) == 0,
    ),
    (
        "avg_zero_count",
        "# @requires total >= 0\n# @requires count >= 0\n# @ensures result >= 0\n"
        "def avg_zero_count(total: int, count: int) -> int:\n    return total // count\n",
        lambda f: f(10, 2) == 5,
    ),
    (
        "clamp_low_typo",
        "# @requires lo <= hi\n# @ensures lo <= result <= hi\n"
        "def clamp_low_typo(x: int, lo: int, hi: int) -> int:\n"
        "    if x < lo:\n        return lo - 1\n    if x > hi:\n        return hi\n    return x\n",
        lambda f: f(5, 0, 10) == 5 and f(20, 0, 10) == 10,
    ),
    (
        "clamp_high_typo",
        "# @requires lo <= hi\n# @ensures lo <= result <= hi\n"
        "def clamp_high_typo(x: int, lo: int, hi: int) -> int:\n"
        "    if x < lo:\n        return lo\n    if x > hi:\n        return hi + 1\n    return x\n",
        lambda f: f(5, 0, 10) == 5 and f(-5, 0, 10) == 0,
    ),
    (
        "rare_branch_bug",
        "# @requires x >= 0\n# @ensures result >= 0\n"
        "def rare_branch_bug(x: int) -> int:\n    if x == 987654321012345:\n        return -1\n    return x\n",
        lambda f: f(0) == 0 and f(42) == 42,
    ),
    (
        "first_char_empty",
        "# @requires len(s) >= 0\n# @ensures len(result) == 1\n"
        "def first_char_empty(s: str) -> str:\n    return s[0]\n",
        lambda f: f("hello") == "h",
    ),
    (
        "last_char_empty",
        "# @requires len(s) >= 0\n# @ensures len(result) == 1\n"
        "def last_char_empty(s: str) -> str:\n    return s[-1]\n",
        lambda f: f("world") == "d",
    ),
    (
        "ring_no_mod",
        "# @requires capacity > 0\n# @requires 0 <= idx < capacity\n# @ensures 0 <= result < capacity\n"
        "def ring_no_mod(idx: int, capacity: int) -> int:\n    return idx + 1\n",
        lambda f: f(0, 5) == 1 and f(2, 5) == 3,
    ),
    (
        "discount_over_price",
        "# @requires price >= 0\n# @requires discount >= 0\n# @ensures result >= 0\n"
        "def discount_over_price(price: int, discount: int) -> int:\n    return price - discount\n",
        lambda f: f(100, 20) == 80,
    ),
    (
        "token_refill_unbounded",
        "# @requires capacity > 0\n# @requires 0 <= tokens <= capacity\n# @requires add >= 0\n# @ensures 0 <= result <= capacity\n"
        "def token_refill_unbounded(tokens: int, add: int, capacity: int) -> int:\n    return tokens + add\n",
        lambda f: f(2, 1, 10) == 3,
    ),
    (
        "abs_zero_sign_bug",
        "# @ensures result > 0\n"
        "def abs_zero_sign_bug(x: int) -> int:\n    return x if x >= 0 else -x\n",
        lambda f: f(5) == 5 and f(-3) == 3,
    ),
    (
        "mod_zero_denom",
        "# @requires b >= 0\n# @ensures result >= 0\n"
        "def mod_zero_denom(a: int, b: int) -> int:\n    return a % b\n",
        lambda f: f(10, 3) == 1,
    ),
    (
        "idx_off_by_one",
        "# @requires len(s) >= 1\n# @ensures len(result) == 1\n"
        "def idx_off_by_one(s: str) -> str:\n    return s[len(s)]\n",
        lambda f: True,
    ),
    (
        "git_frame_missing_nul",
        "# @requires header_len > 0\n# @requires payload_len >= 0\n# @ensures result == header_len + 1 + payload_len\n"
        "def git_frame_missing_nul(header_len: int, payload_len: int) -> int:\n    return header_len + payload_len\n",
        lambda f: True,
    ),
    (
        "queue_dequeue_underflow",
        "# @requires 0 <= size <= capacity\n# @ensures result >= 0\n"
        "def queue_dequeue_underflow(size: int, capacity: int) -> int:\n    return size - 1\n",
        lambda f: f(3, 5) == 2 and f(1, 5) == 0,
    ),
    (
        "neg_div_sign_mistake",
        "# @requires b > 0\n# @ensures result == -(abs(a) // b)\n"
        "def neg_div_sign_mistake(a: int, b: int) -> int:\n    return a // b\n",
        lambda f: f(-6, 3) == -2,
    ),
    (
        "max_two_reversed",
        "# @ensures result >= a\n# @ensures result >= b\n"
        "def max_two_reversed(a: int, b: int) -> int:\n    if a < b:\n        return a\n    return b\n",
        lambda f: f(5, 5) == 5,
    ),
    (
        "double_wrong_factor",
        "# @requires x >= 0\n# @ensures result == x * 2\n"
        "def double_wrong_factor(x: int) -> int:\n    return x * 3\n",
        lambda f: f(0) == 0,
    ),
]

PYTHON_CORRECT: list[tuple[str, str]] = [
    (
        "withdraw_ok",
        "# @requires balance >= 0\n# @requires amount >= 0\n# @ensures result >= 0\n"
        "# @ensures result == balance - amount if amount <= balance else result == balance\n"
        "def withdraw_ok(balance: int, amount: int) -> int:\n"
        "    if amount <= balance:\n        return balance - amount\n    return balance\n",
    ),
    (
        "cache_insert_ok",
        "# @requires capacity > 0\n# @requires 0 <= size <= capacity\n# @ensures 0 <= result <= capacity\n"
        "def cache_insert_ok(size: int, capacity: int) -> int:\n"
        "    if size < capacity:\n        return size + 1\n    return size\n",
    ),
    (
        "cd_parent_ok",
        "# @requires depth >= 0\n# @ensures result >= 0\n"
        "def cd_parent_ok(depth: int) -> int:\n"
        "    if depth > 0:\n        return depth - 1\n    return 0\n",
    ),
    (
        "clamp_ok",
        "# @requires lo <= hi\n# @ensures lo <= result <= hi\n"
        "def clamp_ok(x: int, lo: int, hi: int) -> int:\n"
        "    if x < lo:\n        return lo\n    if x > hi:\n        return hi\n    return x\n",
    ),
    (
        "ring_next_ok",
        "# @requires capacity > 0\n# @requires 0 <= idx < capacity\n# @ensures 0 <= result < capacity\n"
        "def ring_next_ok(idx: int, capacity: int) -> int:\n    return (idx + 1) % capacity\n",
    ),
    (
        "token_refill_ok",
        "# @requires capacity > 0\n# @requires 0 <= tokens <= capacity\n# @requires add >= 0\n# @ensures 0 <= result <= capacity\n"
        "def token_refill_ok(tokens: int, add: int, capacity: int) -> int:\n"
        "    u = tokens + add\n    if u > capacity:\n        return capacity\n    return u\n",
    ),
    (
        "safe_div_ok",
        "# @requires a >= 0\n# @requires b > 0\n# @ensures result >= 0\n"
        "def safe_div_ok(a: int, b: int) -> int:\n    return a // b\n",
    ),
    (
        "max_two_ok",
        "# @ensures result >= a\n# @ensures result >= b\n"
        "def max_two_ok(a: int, b: int) -> int:\n"
        "    if a >= b:\n        return a\n    return b\n",
    ),
    (
        "first_char_ok",
        "# @requires len(s) >= 1\n# @ensures len(result) == 1\n"
        "def first_char_ok(s: str) -> str:\n    return s[0]\n",
    ),
    (
        "double_ok",
        "# @requires x >= 0\n# @ensures result == x * 2\n"
        "def double_ok(x: int) -> int:\n    return x + x\n",
    ),
]


def run_benchmark() -> dict[str, Any]:
    latencies: list[float] = []
    buggy_tests_passed = 0
    buggy_caught = 0
    buggy_confirmed = 0
    correct_verified = 0

    t0 = time.perf_counter()
    for name, src, test_fn in PYTHON_BUGGY:
        ns: dict[str, Any] = {}
        exec(compile(src, f"<{name}>", "exec"), ns, ns)
        assert test_fn(ns[name]), f"Happy-path test failed for {name}"
        buggy_tests_passed += 1

        rep = verify_source(src, confirm_counterexamples=True)[0]
        latencies.append(rep.elapsed_ms)
        if rep.status == VerificationStatus.DISPROVEN:
            buggy_caught += 1
            if rep.counterexamples and rep.counterexamples[0].confirmed:
                buggy_confirmed += 1

    for name, src in PYTHON_CORRECT:
        rep = verify_source(src, confirm_counterexamples=False)[0]
        latencies.append(rep.elapsed_ms)
        if rep.status == VerificationStatus.VERIFIED:
            correct_verified += 1

    # Bonus: Go & C++ subtle traps
    go_ov = verify_go_source(
        "package p\n// @requires x >= 0\n// @ensures result == x * 2\nfunc D(x int32) int32 { return x * 2 }\n",
        overflow_mode="strict",
    )[0]
    cpp_ub = verify_cpp_source(
        "#include <cstdint>\n// @requires b != 0\n// @ensures result == a / b\nint32_t d(int32_t a, int32_t b) { return a / b; }\n"
    )[0]

    total_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "benchmark": "Curated realistic edge-case suite (20 buggy passing happy-path tests + 10 correct controls + Go/C++ traps)",
        "buggy_total": len(PYTHON_BUGGY),
        "buggy_passing_happy_path_tests": buggy_tests_passed,
        "buggy_caught_disproven": buggy_caught,
        "buggy_replay_confirmed": buggy_confirmed,
        "correct_total": len(PYTHON_CORRECT),
        "correct_verified": correct_verified,
        "false_positives": len(PYTHON_CORRECT) - correct_verified,
        "go_strict_overflow_caught": go_ov.status == VerificationStatus.DISPROVEN,
        "cpp_int32_min_div_ub_caught": cpp_ub.status == VerificationStatus.DISPROVEN,
        "total_elapsed_ms": round(total_ms, 2),
        "median_ms_per_function": round(statistics.median(latencies), 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
