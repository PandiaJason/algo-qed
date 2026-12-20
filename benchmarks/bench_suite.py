"""ALGO(qed) verification benchmark suite."""

from __future__ import annotations

import json
import time
from pathlib import Path

from algo_qed.api import verify_directory


def run_benchmarks() -> dict:
    examples_dir = Path(__file__).resolve().parent.parent / "examples"
    start = time.perf_counter()
    reports = verify_directory(examples_dir)
    total_ms = (time.perf_counter() - start) * 1000.0

    by_status: dict[str, int] = {}
    items = []
    for r in reports:
        by_status[r.status.value] = by_status.get(r.status.value, 0) + 1
        items.append(
            {
                "function": r.function_name,
                "status": r.status.value,
                "elapsed_ms": round(r.elapsed_ms, 2),
                "obligations": len(r.obligations),
                "correctness_kind": r.correctness_kind,
            }
        )

    return {
        "total_functions": len(reports),
        "total_elapsed_ms": round(total_ms, 2),
        "status_counts": by_status,
        "results": items,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
