"""Before/after bug-fix proof showcase across Python, Go, and C++.

For each classic real-world bug pattern, runs ALGO(qed) on BOTH:
  - the buggy version  (expects DISPROVEN with concrete counterexample)
  - the fixed version  (expects VERIFIED ∎ for all inputs)

Zero imports required in target code (uses `# @requires` / `// @requires` comments).

Run:
    python benchmarks/before_after_fixes.py
"""

from __future__ import annotations

import json
import time
from typing import Any

from algo_qed.frontends.cpp import CppFrontend
from algo_qed.frontends.go import GoFrontend
from algo_qed.frontends.python import PythonFrontend
from algo_qed.symbolic import SymbolicLimits
from algo_qed.verification import Verifier

CASES: list[dict[str, Any]] = [
    {
        "id": "py_withdraw_guard",
        "language": "python",
        "title": "Python — Balance withdrawal edge case (passes happy-path tests)",
        "overflow_mode": "auto",
        "before": """
# @requires balance >= 0
# @requires amount >= 0
# @ensures result >= 0
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance - 1
""",
        "after": """
# @requires balance >= 0
# @requires amount >= 0
# @ensures result >= 0
# @ensures result == balance - amount if amount <= balance else result == balance
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance
""",
    },
    {
        "id": "py_dict_keyerror",
        "language": "python",
        "title": "Python — Unguarded dictionary lookup (KeyError)",
        "overflow_mode": "auto",
        "before": """
# @ensures result >= 0
def lookup_weight(code: str) -> int:
    weights = {'o': 4, 'o|': 2, '.|': 1}
    return weights[code]
""",
        "after": """
# @ensures result >= 0
def lookup_weight(code: str) -> int:
    weights = {'o': 4, 'o|': 2, '.|': 1}
    if code in weights:
        return weights[code]
    return weights.get(code, 0)
""",
    },
    {
        "id": "go_midpoint_overflow",
        "language": "go",
        "title": "Go — Binary-search midpoint int32 overflow (--overflow-mode strict)",
        "overflow_mode": "strict",
        "before": """package main

// @requires lo >= 0 and hi >= lo
// @ensures result >= lo and result <= hi
func midpoint(lo int32, hi int32) int32 {
    return (lo + hi) / 2
}
""",
        "after": """package main

// @requires lo >= 0 and hi >= lo
// @ensures result >= lo and result <= hi
func midpoint(lo int32, hi int32) int32 {
    return lo + (hi - lo) / 2
}
""",
    },
    {
        "id": "cpp_int_min_div",
        "language": "cpp",
        "title": "C++ — INT32_MIN / -1 signed division Undefined Behaviour",
        "overflow_mode": "auto",
        "before": """
// @ensures true
int safe_div(int a, int b) {
    if (b == 0) return 0;
    return a / b;
}
""",
        "after": """
// @ensures true
int safe_div(int a, int b) {
    if (b == 0) return 0;
    if (a == -2147483648 && b == -1) return 2147483647;
    return a / b;
}
""",
    },
    {
        "id": "cpp_int_min_neg",
        "language": "cpp",
        "title": "C++ — -INT32_MIN signed negation Undefined Behaviour",
        "overflow_mode": "auto",
        "before": """
// @ensures true
int safe_abs(int x) {
    if (x < 0) return -x;
    return x;
}
""",
        "after": """
// @ensures true
int safe_abs(int x) {
    if (x == -2147483648) return 2147483647;
    if (x < 0) return -x;
    return x;
}
""",
    },
]


def _verify(lang: str, source: str, overflow_mode: str, confirm_replay: bool) -> dict[str, Any]:
    t0 = time.perf_counter()
    if lang == "python":
        fe = PythonFrontend()
    elif lang == "go":
        fe = GoFrontend()
    else:
        fe = CppFrontend()
    mod = fe.parse_source(source, file_path=f"case.{ {'python':'py','go':'go','cpp':'cpp'}[lang] }")
    fn = mod.functions[0]
    verifier = Verifier(
        limits=SymbolicLimits(overflow_mode=overflow_mode, solver_timeout_ms=3000),
        confirm_counterexamples=confirm_replay and lang == "python",
    )
    rep = verifier.verify_function(fn)
    ms = (time.perf_counter() - t0) * 1000.0
    cex = rep.counterexamples[0] if rep.counterexamples else None
    return {
        "status": rep.status.value,
        "elapsed_ms": round(ms, 2),
        "violated": cex.violated_contract if cex else None,
        "inputs": cex.inputs if cex else {},
        "confirmed_by_replay": bool(cex and cex.confirmed),
    }


def main() -> None:
    results = []
    all_passed = True
    for case in CASES:
        before = _verify(case["language"], case["before"], case["overflow_mode"], confirm_replay=True)
        after = _verify(case["language"], case["after"], case["overflow_mode"], confirm_replay=False)
        ok = before["status"] == "DISPROVEN" and after["status"] == "VERIFIED"
        all_passed = all_passed and ok
        results.append({
            "id": case["id"],
            "language": case["language"],
            "title": case["title"],
            "before": before,
            "after": after,
            "matched_expectation": ok,
        })
    print(json.dumps({"all_passed": all_passed, "cases": results}, indent=2))
    if not all_passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
