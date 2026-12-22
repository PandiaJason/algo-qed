"""Un-cherry-picked benchmark audit against OpenAI's official HumanEval (164 problems).

Downloads `HumanEval.jsonl.gz` from OpenAI's public repository (or reads a local
copy via `--data`), combines each problem's `prompt` + `canonical_solution`,
and runs ALGO(qed) with zero contracts and zero edits.

Run:
    python benchmarks/humaneval_audit.py
"""

from __future__ import annotations

import argparse
import gzip
import json
import statistics
import time
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from algo_qed.frontends.python import PythonFrontend
from algo_qed.symbolic import SymbolicLimits
from algo_qed.verification import Verifier

HUMANEVAL_URL = (
    "https://github.com/openai/human-eval/raw/master/data/HumanEval.jsonl.gz"
)


def _load_problems(data_path: Path | None) -> list[dict[str, Any]]:
    if data_path is not None and data_path.exists():
        raw = data_path.read_bytes()
    else:
        with urllib.request.urlopen(HUMANEVAL_URL, timeout=30) as resp:
            raw = resp.read()
    text = gzip.decompress(raw).decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def run_humaneval_audit(data_path: Path | None = None, timeout_ms: int = 1500) -> dict[str, Any]:
    problems = _load_problems(data_path)
    frontend = PythonFrontend()
    verifier = Verifier(
        limits=SymbolicLimits(solver_timeout_ms=timeout_ms, max_paths=32, max_loop_unroll=4),
        confirm_counterexamples=False,
    )

    status_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    disproven_examples: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    t0 = time.perf_counter()
    for prob in problems:
        tid = prob["task_id"]
        entry = prob["entry_point"]
        source = prob["prompt"] + prob["canonical_solution"]
        try:
            mod = frontend.parse_source(source, file_path=f"{tid}.py")
            fn = next((f for f in mod.functions if f.name == entry), None)
            if fn is None:
                status_counts["ERROR"] += 1
                reason_counts["entry_point_not_found"] += 1
                continue
            known = {f.name: f for f in mod.functions}
            rep = verifier.verify_function(fn, known_functions=known)
        except Exception as exc:
            status_counts["ERROR"] += 1
            reason_counts[type(exc).__name__] += 1
            continue

        status_counts[rep.status.value] += 1
        latencies_ms.append(rep.elapsed_ms)

        if rep.status.value == "DISPROVEN" and len(disproven_examples) < 10:
            cex = rep.counterexamples[0] if rep.counterexamples else None
            disproven_examples.append(
                {
                    "task_id": tid,
                    "function": entry,
                    "violated": cex.violated_contract if cex else None,
                    "inputs": cex.inputs if cex else {},
                }
            )
        elif rep.status.value in ("UNSUPPORTED", "INCONCLUSIVE", "ERROR"):
            msg = rep.error_message or next((o.reason for o in rep.obligations if o.reason), "unknown")
            bucket = (msg or "unknown").split(":")[0].split("(")[0].strip()[:60]
            reason_counts[bucket] += 1

    total = len(problems)
    total_ms = (time.perf_counter() - t0) * 1000.0
    pct = {k: round(100.0 * v / total, 1) for k, v in sorted(status_counts.items())} if total else {}

    return {
        "benchmark": "OpenAI HumanEval (164 canonical solutions, zero contracts, zero edits)",
        "total_problems": total,
        "total_elapsed_ms": round(total_ms, 2),
        "median_ms_per_problem": round(statistics.median(latencies_ms), 2) if latencies_ms else 0.0,
        "status_counts": dict(sorted(status_counts.items())),
        "status_percentages": pct,
        "sample_disproven": disproven_examples,
        "top_unsupported_or_inconclusive_reasons": reason_counts.most_common(10),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=None, help="Optional local HumanEval.jsonl.gz")
    parser.add_argument("--timeout", type=int, default=1500, help="Solver timeout per problem (ms)")
    args = parser.parse_args()
    print(json.dumps(run_humaneval_audit(args.data, args.timeout), indent=2))


if __name__ == "__main__":
    main()
