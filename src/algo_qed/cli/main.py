"""Command-line interface for ALGO(qed)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from algo_qed.__version__ import PRODUCT_NAME, SYMBOL, TAGLINE, __version__
from algo_qed.api.public import (
    explain_report,
    replay_saved_counterexample,
    verify_directory,
    verify_file,
)
from algo_qed.diagnostics.errors import ALGOQedError
from algo_qed.semantics.status import VerificationStatus


def _worst_status(statuses: list[VerificationStatus]) -> VerificationStatus:
    if not statuses:
        return VerificationStatus.ERROR
    priority = [
        VerificationStatus.ERROR,
        VerificationStatus.INVALID_CONTRACT,
        VerificationStatus.DISPROVEN,
        VerificationStatus.UNSUPPORTED,
        VerificationStatus.INCONCLUSIVE,
        VerificationStatus.BOUNDED_VERIFIED,
        VerificationStatus.VERIFIED,
    ]
    for st in priority:
        if st in statuses:
            return st
    return VerificationStatus.VERIFIED


def _cmd_verify(args: argparse.Namespace) -> int:
    target = Path(args.target)
    try:
        if target.is_dir():
            reports = verify_directory(
                target,
                solver=args.solver,
                timeout_ms=args.timeout,
                max_paths=args.max_paths,
                max_loop_unroll=args.max_loop_unroll,
                export_smtlib=args.export_smtlib,
                confirm_counterexamples=not args.no_replay,
            )
        else:
            reports = verify_file(
                target,
                function=args.function,
                solver=args.solver,
                timeout_ms=args.timeout,
                max_paths=args.max_paths,
                max_loop_unroll=args.max_loop_unroll,
                export_smtlib=args.export_smtlib,
                confirm_counterexamples=not args.no_replay,
            )
    except ALGOQedError as exc:
        print(f"ALGO(qed) error: {exc}", file=sys.stderr)
        return VerificationStatus.ERROR.exit_code

    if not reports:
        print("No contracted functions found to verify.")
        return 0

    if args.format == "json":
        payload = [r.to_dict() for r in reports]
        output = json.dumps(payload[0] if len(payload) == 1 else payload, indent=2)
        print(output)
    else:
        for i, report in enumerate(reports):
            if i > 0:
                print()
            print(str(report))
            if args.export_smtlib and report.artifact and report.artifact.smtlib:
                print()
                print("; ── SMT-LIB2 Export ──")
                print(report.artifact.smtlib)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [r.to_dict() for r in reports]
        out_path.write_text(
            json.dumps(payload[0] if len(payload) == 1 else payload, indent=2),
            encoding="utf-8",
        )

    return _worst_status([r.status for r in reports]).exit_code


def _cmd_explain(args: argparse.Namespace) -> int:
    try:
        print(explain_report(args.report))
        return 0
    except Exception as exc:
        print(f"Error reading report: {exc}", file=sys.stderr)
        return 1


def _cmd_replay(args: argparse.Namespace) -> int:
    try:
        result = replay_saved_counterexample(args.counterexample, timeout_s=args.timeout / 1000.0)
        print(json.dumps(result, indent=2))
        return 0 if result.get("ok") or "exception" in result else 1
    except Exception as exc:
        print(f"Error replaying counterexample: {exc}", file=sys.stderr)
        return 1


def _cmd_capabilities(_args: argparse.Namespace) -> int:
    caps = {
        "product": PRODUCT_NAME,
        "version": __version__,
        "frontends": {
            "python": "IMPLEMENTED (safe AST subset)",
            "go": "PLANNED (Phase 3)",
            "cpp": "PLANNED (Phase 3)",
        },
        "solvers": {
            "z3": "IMPLEMENTED (primary backend, SMT-LIB2 export)",
            "cvc5": "PLANNED (Phase 4)",
        },
        "verification_features": {
            "preconditions_and_vacuity_check": "IMPLEMENTED",
            "postconditions": "IMPLEMENTED",
            "runtime_safety_div_mod_bounds": "IMPLEMENTED",
            "inductive_loop_invariants": "IMPLEMENTED",
            "bounded_loop_unrolling": "IMPLEMENTED (explicitly BOUNDED_VERIFIED)",
            "termination_decreases": "IMPLEMENTED",
            "function_contract_composition": "IMPLEMENTED",
            "old_state_and_modifies_frame": "IMPLEMENTED",
            "quantifiers_forall_exists": "IMPLEMENTED",
            "isolated_counterexample_replay": "IMPLEMENTED",
            "smtlib2_export": "IMPLEMENTED",
            "independent_proof_checker": "PLANNED (Phase 4)",
            "machine_code_verification": "PLANNED (Phase 6)",
        },
    }
    print(json.dumps(caps, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="algo-qed",
        description=f"{PRODUCT_NAME} — {TAGLINE} {SYMBOL}",
    )
    parser.add_argument("--version", action="version", version=f"{PRODUCT_NAME} {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser("verify", help="Formally verify a Python file or directory.")
    p_verify.add_argument("target", help="Path to a Python file or directory.")
    p_verify.add_argument("--function", "-f", help="Verify only the named function.")
    p_verify.add_argument("--solver", default="z3", help="SMT solver backend (default: z3).")
    p_verify.add_argument("--timeout", type=int, default=10_000, help="Solver timeout in ms.")
    p_verify.add_argument("--max-paths", type=int, default=128, help="Max symbolic paths.")
    p_verify.add_argument(
        "--max-loop-unroll", type=int, default=16, help="Max unroll bound for loops without invariants."
    )
    p_verify.add_argument(
        "--format", choices=("text", "json"), default="text", help="Output report format."
    )
    p_verify.add_argument(
        "--export-smtlib", action="store_true", help="Include SMT-LIB2 verification conditions."
    )
    p_verify.add_argument("--output", "-o", help="Write JSON report artifact to file.")
    p_verify.add_argument(
        "--no-replay", action="store_true", help="Disable isolated concrete counterexample replay."
    )
    p_verify.set_defaults(func=_cmd_verify)

    p_explain = sub.add_parser("explain", help="Explain a saved JSON verification report.")
    p_explain.add_argument("report", help="Path to JSON verification report.")
    p_explain.set_defaults(func=_cmd_explain)

    p_replay = sub.add_parser("replay", help="Replay a saved counterexample in an isolated sandbox.")
    p_replay.add_argument("counterexample", help="Path to counterexample JSON file.")
    p_replay.add_argument("--timeout", type=int, default=2000, help="Replay timeout in ms.")
    p_replay.set_defaults(func=_cmd_replay)

    p_caps = sub.add_parser("capabilities", help="Display implemented vs planned capabilities.")
    p_caps.set_defaults(func=_cmd_capabilities)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
