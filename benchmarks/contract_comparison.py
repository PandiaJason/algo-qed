"""Reproducible 3-way comparison on functional-contract & narrow-constraint bugs.

Compares ALGO(qed) vs Random Fuzzing (1,000 trials) vs Hypothesis (1,000 examples)
using the exact same Python postcondition/precondition specification on every case.

Includes:
  - 10 narrow-constraint ("needle-in-a-haystack") buggy functions
  - 5 clean control functions (bug-free) to verify 0 false positives

Run:
    python benchmarks/contract_comparison.py
"""

from __future__ import annotations

import json
import random
import statistics
import time
from typing import Any, Callable

from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import strategies as st

from algo_qed.frontends.python import PythonFrontend
from algo_qed.symbolic import SymbolicLimits
from algo_qed.verification import Verifier

CASES: list[dict[str, Any]] = [
    {
        "name": "exact_magic_token",
        "kind": "buggy_needle",
        "source": """
# @requires x >= 0
# @ensures result >= 0
def exact_magic_token(x: int) -> int:
    if x == 4281739:
        return -1
    return x
""",
        "pre": lambda x: x >= 0,
        "post": lambda x, r: r >= 0,
        "params": [("x", 0, 10_000_000)],
    },
    {
        "name": "linear_relation_trap",
        "kind": "buggy_needle",
        "source": """
# @requires a >= 0
# @requires b >= 0
# @ensures result >= 0
def linear_relation_trap(a: int, b: int) -> int:
    if a * 3 - b == 1337 and a > 1000:
        return -1
    return a + b
""",
        "pre": lambda a, b: a >= 0 and b >= 0,
        "post": lambda a, b, r: r >= 0,
        "params": [("a", 0, 100_000), ("b", 0, 100_000)],
    },
    {
        "name": "guarded_div_by_zero",
        "kind": "buggy_needle",
        "source": """
# @requires key >= 0
# @requires d >= 0
# @ensures result >= 0
def guarded_div_by_zero(key: int, d: int) -> int:
    if key == 777777 and d == 0:
        return 100 // d
    return key
""",
        "pre": lambda key, d: key >= 0 and d >= 0,
        "post": lambda key, d, r: r >= 0,
        "params": [("key", 0, 1_000_000), ("d", 0, 1_000_000)],
    },
    {
        "name": "narrow_window_bug",
        "kind": "buggy_needle",
        "source": """
# @requires amount >= 0
# @ensures result <= amount
def narrow_window_bug(amount: int) -> int:
    if amount > 500000 and amount < 500005:
        return amount + 1
    return amount
""",
        "pre": lambda amount: amount >= 0,
        "post": lambda amount, r: r <= amount,
        "params": [("amount", 0, 1_000_000)],
    },
    {
        "name": "fee_cap_violation",
        "kind": "buggy_needle",
        "source": """
# @requires price >= 0
# @ensures result >= 0
# @ensures result <= price
def fee_cap_violation(price: int) -> int:
    if price == 999999:
        return price + 1
    if price >= 10:
        return price - 1
    return price
""",
        "pre": lambda price: price >= 0,
        "post": lambda price, r: r >= 0 and r <= price,
        "params": [("price", 0, 10_000_000)],
    },
    {
        "name": "two_var_equality_trap",
        "kind": "buggy_needle",
        "source": """
# @requires x >= 1000
# @requires y >= 1000
# @ensures result >= 0
def two_var_equality_trap(x: int, y: int) -> int:
    if x == y and x > 100000:
        return -5
    return x + y
""",
        "pre": lambda x, y: x >= 1000 and y >= 1000,
        "post": lambda x, y, r: r >= 0,
        "params": [("x", 1000, 1_000_000), ("y", 1000, 1_000_000)],
    },
    {
        "name": "modulo_trigger_bug",
        "kind": "buggy_needle",
        "source": """
# @requires n >= 1
# @ensures result >= 0
def modulo_trigger_bug(n: int) -> int:
    if n % 99991 == 42 and n > 500000:
        return -1
    return n % 100
""",
        "pre": lambda n: n >= 1,
        "post": lambda n, r: r >= 0,
        "params": [("n", 1, 10_000_000)],
    },
    {
        "name": "coupon_negative_total",
        "kind": "buggy_needle",
        "source": """
# @requires total >= 0
# @requires discount >= 0
# @ensures result >= 0
def coupon_negative_total(total: int, discount: int) -> int:
    if total == 314159 and discount == 314160:
        return total - discount
    if discount <= total:
        return total - discount
    return total
""",
        "pre": lambda total, discount: total >= 0 and discount >= 0,
        "post": lambda total, discount, r: r >= 0,
        "params": [("total", 0, 1_000_000), ("discount", 0, 1_000_000)],
    },
    {
        "name": "boundary_32bit_overflow_like",
        "kind": "buggy_needle",
        "source": """
# @requires balance >= 0
# @ensures result >= 0
def boundary_32bit_overflow_like(balance: int) -> int:
    if balance == 2147483647:
        return -2147483648
    return balance
""",
        "pre": lambda balance: balance >= 0,
        "post": lambda balance, r: r >= 0,
        "params": [("balance", 0, 2_147_483_647)],
    },
    {
        "name": "three_var_checksum_trap",
        "kind": "buggy_needle",
        "source": """
# @requires a >= 0
# @requires b >= 0
# @requires c >= 0
# @ensures result == a + b + c
def three_var_checksum_trap(a: int, b: int, c: int) -> int:
    if a == 100 and b == 200 and c == 300:
        return a + b + c + 1
    return a + b + c
""",
        "pre": lambda a, b, c: a >= 0 and b >= 0 and c >= 0,
        "post": lambda a, b, c, r: r == a + b + c,
        "params": [("a", 0, 1000), ("b", 0, 1000), ("c", 0, 1000)],
    },
    # --- Control group (correct functions) ---
    {
        "name": "safe_withdraw",
        "kind": "control",
        "source": """
# @requires balance >= 0
# @requires amount >= 0
# @ensures result >= 0
# @ensures result == balance - amount if amount <= balance else result == balance
def safe_withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance
""",
        "pre": lambda balance, amount: balance >= 0 and amount >= 0,
        "post": lambda balance, amount, r: r >= 0 and (r == balance - amount if amount <= balance else r == balance),
        "params": [("balance", 0, 1_000_000), ("amount", 0, 1_000_000)],
    },
    {
        "name": "safe_clamp",
        "kind": "control",
        "source": """
# @requires lo <= hi
# @ensures lo <= result <= hi
def safe_clamp(x: int, lo: int, hi: int) -> int:
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x
""",
        "pre": lambda x, lo, hi: lo <= hi,
        "post": lambda x, lo, hi, r: lo <= r <= hi,
        "params": [("x", -1000, 1000), ("lo", -1000, 1000), ("hi", -1000, 1000)],
    },
    {
        "name": "safe_abs_diff",
        "kind": "control",
        "source": """
# @ensures result >= 0
def safe_abs_diff(a: int, b: int) -> int:
    if a >= b:
        return a - b
    return b - a
""",
        "pre": lambda a, b: True,
        "post": lambda a, b, r: r >= 0,
        "params": [("a", -10_000, 10_000), ("b", -10_000, 10_000)],
    },
    {
        "name": "safe_div_guarded",
        "kind": "control",
        "source": """
# @requires a >= 0
# @ensures result >= 0
def safe_div_guarded(a: int, b: int) -> int:
    if b <= 0:
        return 0
    return a // b
""",
        "pre": lambda a, b: a >= 0,
        "post": lambda a, b, r: r >= 0,
        "params": [("a", 0, 10_000), ("b", -10_000, 10_000)],
    },
    {
        "name": "safe_cap_fee",
        "kind": "control",
        "source": """
# @requires price >= 0
# @ensures result >= 0
# @ensures result <= price
def safe_cap_fee(price: int) -> int:
    if price >= 10:
        return price - 1
    return price
""",
        "pre": lambda price: price >= 0,
        "post": lambda price, r: 0 <= r <= price,
        "params": [("price", 0, 10_000_000)],
    },
]


def _compile_fn(case: dict[str, Any]) -> Callable[..., Any]:
    ns: dict[str, Any] = {}
    exec(compile(case["source"], f"<{case['name']}>", "exec"), ns)
    return ns[case["name"]]


def _run_fuzz(case: dict[str, Any], fn: Callable[..., Any], trials: int = 1000, seed: int = 42) -> tuple[bool, float]:
    t0 = time.perf_counter()
    rng = random.Random(seed)
    params = case["params"]
    pre = case["pre"]
    post = case["post"]
    for _ in range(trials):
        args = [rng.randint(lo, hi) for _, lo, hi in params]
        if not pre(*args):
            continue
        try:
            res = fn(*args)
            if not post(*args, res):
                return True, (time.perf_counter() - t0) * 1000.0
        except Exception:
            return True, (time.perf_counter() - t0) * 1000.0
    return False, (time.perf_counter() - t0) * 1000.0


def _run_hypothesis(case: dict[str, Any], fn: Callable[..., Any], max_examples: int = 1000) -> tuple[bool, float]:
    t0 = time.perf_counter()
    strats = [st.integers(min_value=lo, max_value=hi) for _, lo, hi in case["params"]]
    pre = case["pre"]
    post = case["post"]

    @settings(
        max_examples=max_examples,
        deadline=None,
        database=None,
        phases=[Phase.explicit, Phase.generate],
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    @given(st.tuples(*strats))
    def _prop(args: tuple[int, ...]) -> None:
        if not pre(*args):
            return
        res = fn(*args)
        assert post(*args, res)

    try:
        _prop()
        return False, (time.perf_counter() - t0) * 1000.0
    except Exception:
        return True, (time.perf_counter() - t0) * 1000.0


def run_benchmark() -> dict[str, Any]:
    fe = PythonFrontend()
    verifier = Verifier(
        limits=SymbolicLimits(solver_timeout_ms=2000, max_paths=32, max_loop_unroll=4),
        confirm_counterexamples=True,
    )

    rows = []
    q_times, f_times, h_times = [], [], []
    buggy_q = buggy_f = buggy_h = buggy_conf = 0
    ctrl_verified = ctrl_fp_q = 0

    for case in CASES:
        fn = _compile_fn(case)
        t0 = time.perf_counter()
        mod = fe.parse_source(case["source"], f"{case['name']}.py")
        rep = verifier.verify_function(mod.functions[0])
        q_ms = (time.perf_counter() - t0) * 1000.0
        q_hit = rep.status.value == "DISPROVEN"
        q_conf = bool(rep.counterexamples and rep.counterexamples[0].confirmed)

        f_hit, f_ms = _run_fuzz(case, fn)
        h_hit, h_ms = _run_hypothesis(case, fn)
        q_times.append(q_ms)
        f_times.append(f_ms)
        h_times.append(h_ms)

        if case["kind"] == "buggy_needle":
            buggy_q += int(q_hit)
            buggy_conf += int(q_conf)
            buggy_f += int(f_hit)
            buggy_h += int(h_hit)
        else:
            if rep.status.value == "VERIFIED":
                ctrl_verified += 1
            if q_hit:
                ctrl_fp_q += 1

        rows.append({
            "name": case["name"],
            "kind": case["kind"],
            "algo_qed": rep.status.value,
            "qed_confirmed": q_conf,
            "qed_ms": round(q_ms, 2),
            "fuzz_1000_caught": f_hit,
            "hypothesis_1000_caught": h_hit,
        })

    return {
        "benchmark": "Functional-Contract & Narrow-Constraint 3-Way Comparison (10 buggy needles + 5 controls)",
        "buggy_needle_caught": {
            "algo_qed": f"{buggy_q}/10 ({buggy_conf}/10 replay-confirmed)",
            "random_fuzz_1000": f"{buggy_f}/10",
            "hypothesis_1000": f"{buggy_h}/10",
        },
        "control_group": {
            "algo_qed_verified": f"{ctrl_verified}/5",
            "algo_qed_false_positives": ctrl_fp_q,
            "random_fuzz_can_prove": False,
            "hypothesis_can_prove": False,
        },
        "median_ms": {
            "algo_qed": round(statistics.median(q_times), 2),
            "random_fuzz_1000": round(statistics.median(f_times), 2),
            "hypothesis_1000": round(statistics.median(h_times), 2),
        },
        "cases": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
