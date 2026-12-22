"""Empirical 3-way comparison: ALGO(qed) vs Random Fuzzing vs Hypothesis.

Dataset: official `bigcode/humanevalpack` (Python split, 164 problems).
Property: unhandled runtime crash (zero contracts, zero problem-specific hints).

Run:
    python benchmarks/differential_comparison.py --data /path/to/humanevalpack_python.json
"""

from __future__ import annotations

import argparse
import inspect
import json
import random
import signal
import statistics
import sys
import time
import typing
from collections import Counter
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import strategies as st

from algo_qed.frontends.python import PythonFrontend
from algo_qed.symbolic import SymbolicLimits
from algo_qed.verification import Verifier


class _TimeUp(BaseException):
    pass


def _alarm_handler(_signum: int, _frame: Any) -> None:
    raise _TimeUp()


def _passes_example_test(row: dict[str, Any], code: str) -> bool:
    ns: dict[str, Any] = {}
    full = (row.get("import", "") + "\n" + row.get("test_setup", "") + "\n" + code + "\n" + row.get("example_test", ""))
    prev = signal.signal(signal.SIGALRM, _alarm_handler)
    signal.alarm(1)
    try:
        exec(compile(full, "<example_test>", "exec"), ns)
        return True
    except (_TimeUp, Exception):
        return False
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)


def _compile_func(row: dict[str, Any], code: str) -> Any | None:
    ns: dict[str, Any] = {"typing": typing}
    full = (row.get("import", "") + "\n" + row.get("test_setup", "") + "\n" + code)
    try:
        exec(compile(full, f"<{row['task_id']}>", "exec"), ns)
        return ns.get(row["entry_point"])
    except Exception:
        return None


def _rand_value(ann: Any, rng: random.Random) -> Any:
    origin = typing.get_origin(ann)
    args = typing.get_args(ann)
    if ann is int or ann == "int":
        return rng.choice([0, 1, -1, 2, -2, rng.randint(-100, 100), rng.randint(-10**6, 10**6)])
    if ann is float or ann == "float":
        return rng.choice([0.0, 1.0, -1.0, rng.uniform(-100.0, 100.0)])
    if ann is bool or ann == "bool":
        return rng.choice([True, False])
    if ann is str or ann == "str":
        length = rng.choice([0, 1, 2, 3, 5, 10])
        return "".join(rng.choice("abcdeABC012 ()[],.-") for _ in range(length))
    if origin in (list, tuple) and args:
        if origin is tuple and len(args) >= 1 and Ellipsis not in args:
            return tuple(_rand_value(a, rng) for a in args)
        elem = args[0]
        n = rng.choice([0, 1, 2, 3, 5, 8])
        vals = [_rand_value(elem, rng) for _ in range(n)]
        return tuple(vals) if origin is tuple else vals
    if origin is dict and len(args) == 2:
        n = rng.choice([0, 1, 2, 3])
        return {_rand_value(args[0], rng): _rand_value(args[1], rng) for _ in range(n)}
    # Fallback untyped
    return rng.choice([0, 1, -1, "", "a", [], [1, 2]])


def _hyp_strategy(ann: Any) -> Any:
    origin = typing.get_origin(ann)
    args = typing.get_args(ann)
    if ann is int or ann == "int":
        return st.integers(min_value=-10**9, max_value=10**9)
    if ann is float or ann == "float":
        return st.floats(allow_nan=False, allow_infinity=False, min_value=-1e6, max_value=1e6)
    if ann is bool or ann == "bool":
        return st.booleans()
    if ann is str or ann == "str":
        return st.text(max_size=12)
    if origin is list and args:
        return st.lists(_hyp_strategy(args[0]), max_size=8)
    if origin is tuple and args:
        if len(args) == 2 and args[1] is Ellipsis:
            return st.lists(_hyp_strategy(args[0]), max_size=8).map(tuple)
        return st.tuples(*(_hyp_strategy(a) for a in args))
    if origin is dict and len(args) == 2:
        return st.dictionaries(_hyp_strategy(args[0]), _hyp_strategy(args[1]), max_size=6)
    return st.one_of(st.integers(-100, 100), st.text(max_size=6), st.lists(st.integers(-10, 10), max_size=5))


class _TimeUp(BaseException):
    pass


def _alarm_handler(_signum: int, _frame: Any) -> None:
    raise _TimeUp()


def _run_random_fuzz(fn: Any, trials: int = 1000, seed: int = 42) -> tuple[bool, str | None, float]:
    t0 = time.perf_counter()
    rng = random.Random(seed)
    try:
        sig = inspect.signature(fn)
        hints = typing.get_type_hints(fn)
    except (_TimeUp, Exception):
        return False, "signature_error", (time.perf_counter() - t0) * 1000.0
    params = list(sig.parameters.values())
    prev = signal.signal(signal.SIGALRM, _alarm_handler)
    signal.alarm(1)
    try:
        for _ in range(trials):
            args = [_rand_value(hints.get(p.name, Any), rng) for p in params]
            try:
                fn(*args)
            except _TimeUp:
                return False, "timeout", (time.perf_counter() - t0) * 1000.0
            except Exception as exc:
                return True, f"{type(exc).__name__}: {args!r}"[:120], (time.perf_counter() - t0) * 1000.0
    except _TimeUp:
        return False, "timeout", (time.perf_counter() - t0) * 1000.0
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)
    return False, None, (time.perf_counter() - t0) * 1000.0


def _run_hypothesis(fn: Any, max_examples: int = 200) -> tuple[bool, str | None, float]:
    t0 = time.perf_counter()
    try:
        sig = inspect.signature(fn)
        hints = typing.get_type_hints(fn)
    except (_TimeUp, Exception):
        return False, "signature_error", (time.perf_counter() - t0) * 1000.0
    params = list(sig.parameters.values())
    strats = [_hyp_strategy(hints.get(p.name, Any)) for p in params]
    found: list[str] = []

    @settings(
        max_examples=max_examples,
        deadline=None,
        database=None,
        phases=[Phase.explicit, Phase.generate],
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
    )
    @given(st.tuples(*strats))
    def _prop(args: tuple[Any, ...]) -> None:
        try:
            fn(*args)
        except _TimeUp:
            raise
        except Exception as exc:
            found.append(f"{type(exc).__name__}: {list(args)!r}"[:120])
            raise

    prev = signal.signal(signal.SIGALRM, _alarm_handler)
    signal.alarm(1)
    try:
        _prop()
        return False, None, (time.perf_counter() - t0) * 1000.0
    except _TimeUp:
        return False, "timeout", (time.perf_counter() - t0) * 1000.0
    except Exception:
        return True, (found[-1] if found else "exception"), (time.perf_counter() - t0) * 1000.0
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)


def _run_algo_qed(source: str, entry: str, task_id: str, verifier: Verifier, frontend: PythonFrontend) -> tuple[str, bool, str | None, float]:
    t0 = time.perf_counter()
    try:
        mod = frontend.parse_source(source, file_path=f"{task_id}.py")
        fn = next((f for f in mod.functions if f.name == entry), None)
        if fn is None:
            return "ERROR", False, "entry_not_found", (time.perf_counter() - t0) * 1000.0
        known = {f.name: f for f in mod.functions}
        rep = verifier.verify_function(fn, known_functions=known)
    except Exception as exc:
        return "ERROR", False, type(exc).__name__, (time.perf_counter() - t0) * 1000.0

    ms = (time.perf_counter() - t0) * 1000.0
    if rep.status.value == "DISPROVEN":
        cex = rep.counterexamples[0] if rep.counterexamples else None
        confirmed = bool(cex and cex.confirmed)
        detail = f"{cex.violated_contract} @ {cex.inputs}" if cex else "disproven"
        return "DISPROVEN", confirmed, detail[:120], ms
    return rep.status.value, False, None, ms


def run_comparison(data_path: Path, split_field: str = "buggy_solution") -> dict[str, Any]:
    rows = json.loads(data_path.read_text())
    frontend = PythonFrontend()
    verifier = Verifier(
        limits=SymbolicLimits(solver_timeout_ms=1500, max_paths=32, max_loop_unroll=4),
        confirm_counterexamples=True,
    )

    qed_status: Counter[str] = Counter()
    overlap: Counter[str] = Counter()
    qed_times: list[float] = []
    fuzz_times: list[float] = []
    hyp_times: list[float] = []
    qed_confirmed = 0
    qed_only_examples: list[dict[str, Any]] = []
    example_pass_count = 0
    example_pass_qed_caught = 0
    example_pass_fuzz_caught = 0
    example_pass_hyp_caught = 0

    for idx_row, row in enumerate(rows, 1):
        tid = row["task_id"]
        entry = row["entry_point"]
        if idx_row % 20 == 0 or idx_row == len(rows):
            print(f"[{split_field}] {idx_row}/{len(rows)} ({tid})", file=sys.stderr, flush=True)
        code = row["declaration"] + row[split_field]
        passes_ex = _passes_example_test(row, code)
        if passes_ex:
            example_pass_count += 1

        q_st, q_conf, q_det, q_ms = _run_algo_qed(code, entry, tid, verifier, frontend)
        qed_status[q_st] += 1
        qed_times.append(q_ms)
        if q_conf:
            qed_confirmed += 1
        q_hit = q_st == "DISPROVEN"

        fn_obj = _compile_func(row, code)
        if fn_obj is None:
            f_hit, h_hit = False, False
            f_ms, h_ms = 0.0, 0.0
        else:
            f_hit, _f_det, f_ms = _run_random_fuzz(fn_obj)
            h_hit, _h_det, h_ms = _run_hypothesis(fn_obj)
        fuzz_times.append(f_ms)
        hyp_times.append(h_ms)

        if passes_ex:
            if q_hit:
                example_pass_qed_caught += 1
            if f_hit:
                example_pass_fuzz_caught += 1
            if h_hit:
                example_pass_hyp_caught += 1

        key = f"qed={int(q_hit)}_fuzz={int(f_hit)}_hyp={int(h_hit)}"
        overlap[key] += 1

        if q_hit and not f_hit and not h_hit:
            qed_only_examples.append({
                "task_id": tid,
                "entry_point": entry,
                "bug_type": row.get("bug_type"),
                "passes_example_test": passes_ex,
                "confirmed_by_replay": q_conf,
                "detail": q_det,
            })

    return {
        "dataset": f"bigcode/humanevalpack (python, {split_field}, {len(rows)} problems)",
        "example_test_passing_count": example_pass_count,
        "qed_status_counts": dict(sorted(qed_status.items())),
        "qed_disproven_confirmed_by_replay": qed_confirmed,
        "total_crashes_caught": {
            "algo_qed": qed_status["DISPROVEN"],
            "random_fuzz_1000": sum(v for k, v in overlap.items() if "fuzz=1" in k),
            "hypothesis_200": sum(v for k, v in overlap.items() if "hyp=1" in k),
        },
        "on_example_test_passing_subset": {
            "algo_qed": example_pass_qed_caught,
            "random_fuzz_1000": example_pass_fuzz_caught,
            "hypothesis_200": example_pass_hyp_caught,
        },
        "overlap_matrix": dict(sorted(overlap.items())),
        "median_ms": {
            "algo_qed": round(statistics.median(qed_times), 2),
            "random_fuzz_1000": round(statistics.median(fuzz_times), 2),
            "hypothesis_200": round(statistics.median(hyp_times), 2),
        },
        "total_ms": {
            "algo_qed": round(sum(qed_times), 1),
            "random_fuzz_1000": round(sum(fuzz_times), 1),
            "hypothesis_200": round(sum(hyp_times), 1),
        },
        "caught_by_algo_qed_only": qed_only_examples,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--split", choices=["buggy_solution", "canonical_solution"], default="buggy_solution")
    args = parser.parse_args()
    print(json.dumps(run_comparison(args.data, args.split), indent=2))


if __name__ == "__main__":
    main()
