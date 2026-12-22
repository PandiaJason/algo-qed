"""Real-world un-cherry-picked benchmark audit against CPython's standard library.

Run:
    python benchmarks/stdlib_audit.py
"""

from __future__ import annotations

import inspect
import json
import os
import statistics
import time
from collections import Counter
from pathlib import Path

from algo_qed.frontends.python import PythonFrontend
from algo_qed.symbolic import SymbolicLimits
from algo_qed.verification import Verifier

STDLIB_MODULES = [
    "bisect.py",
    "colorsys.py",
    "operator.py",
    "calendar.py",
    "string.py",
    "textwrap.py",
    "stat.py",
    "keyword.py",
    "fnmatch.py",
    "copyreg.py",
]


def run_stdlib_audit(timeout_ms: int = 1500) -> dict:
    stdlib_dir = Path(os.path.dirname(inspect.__file__))
    frontend = PythonFrontend()
    verifier = Verifier(
        limits=SymbolicLimits(solver_timeout_ms=timeout_ms, max_paths=32, max_loop_unroll=4),
        confirm_counterexamples=False,
    )

    status_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    latencies_ms: list[float] = []
    files_scanned = 0

    t0 = time.perf_counter()
    for fname in STDLIB_MODULES:
        fpath = stdlib_dir / fname
        if not fpath.exists():
            continue
        files_scanned += 1
        source = fpath.read_text(encoding="utf-8", errors="ignore")
        try:
            mod = frontend.parse_source(source, file_path=fname)
        except Exception:
            status_counts["ERROR"] += 1
            reason_counts["frontend_parse_error"] += 1
            continue

        known = {fn.name: fn for fn in mod.functions}
        for fn in mod.functions:
            rep = verifier.verify_function(fn, known_functions=known)
            status_counts[rep.status.value] += 1
            latencies_ms.append(rep.elapsed_ms)
            if rep.status.value in ("UNSUPPORTED", "INCONCLUSIVE", "ERROR"):
                msg = rep.error_message or next((o.reason for o in rep.obligations if o.reason), "unknown")
                # Bucket by leading clause for clean summary
                bucket = (msg or "unknown").split(":")[0].split("(")[0].strip()[:60]
                reason_counts[bucket] += 1

    total = sum(status_counts.values())
    total_ms = (time.perf_counter() - t0) * 1000.0
    pct = {k: round(100.0 * v / total, 1) for k, v in sorted(status_counts.items())} if total else {}

    return {
        "benchmark": "CPython standard library (zero contracts, zero edits)",
        "files_scanned": files_scanned,
        "total_functions": total,
        "total_elapsed_ms": round(total_ms, 2),
        "median_ms_per_function": round(statistics.median(latencies_ms), 2) if latencies_ms else 0.0,
        "status_counts": dict(sorted(status_counts.items())),
        "status_percentages": pct,
        "top_unsupported_or_inconclusive_reasons": reason_counts.most_common(10),
    }


if __name__ == "__main__":
    print(json.dumps(run_stdlib_audit(), indent=2))
