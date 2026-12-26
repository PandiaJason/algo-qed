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
                export_smtlib=args.export_smtlib or args.check_proofs,
                confirm_counterexamples=not args.no_replay,
                float_mode=args.float_mode,
                overflow_mode=args.overflow_mode,
            )
        else:
            reports = verify_file(
                target,
                function=args.function,
                solver=args.solver,
                timeout_ms=args.timeout,
                max_paths=args.max_paths,
                max_loop_unroll=args.max_loop_unroll,
                export_smtlib=args.export_smtlib or args.check_proofs,
                confirm_counterexamples=not args.no_replay,
                float_mode=args.float_mode,
                overflow_mode=args.overflow_mode,
            )
    except ALGOQedError as exc:
        print(f"ALGO(qed) error: {exc}", file=sys.stderr)
        return VerificationStatus.ERROR.exit_code

    if not reports:
        print("No contracted functions found to verify.")
        return 2 if args.strict else 0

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

    worst = _worst_status([r.status for r in reports])
    if args.strict and worst == VerificationStatus.BOUNDED_VERIFIED:
        return 3
    return worst.exit_code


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


def _cmd_validate_asm(args: argparse.Namespace) -> int:
    from algo_qed.frontends.python import PythonFrontend
    from algo_qed.machine import validate_translation
    from algo_qed.security.sandbox import validate_source_file

    resolved = validate_source_file(args.target)
    source = resolved.read_text(encoding="utf-8")
    mod = PythonFrontend().parse_source(source, file_path=str(resolved))
    fn = next((f for f in mod.functions if f.name == args.function), None)
    if fn is None:
        print(f"Function '{args.function}' not found in {resolved}", file=sys.stderr)
        return 1
    res = validate_translation(fn, timeout_ms=args.timeout)
    print(json.dumps(res.to_dict(), indent=2))
    return 0 if res.equivalent else 1


def _cmd_mcp(_args: argparse.Namespace) -> int:
    from algo_qed.mcp_server import serve_stdio

    return serve_stdio()


def _cmd_capabilities(_args: argparse.Namespace) -> int:
    caps = {
        "product": PRODUCT_NAME,
        "version": __version__,
        "frontends": {
            "python": "IMPLEMENTED (safe AST subset + short-circuit safety + optional IEEE 754 float64 mode)",
            "go": "IMPLEMENTED (go/parser + signed/unsigned fixed-width bit-vector overflow checks)",
            "cpp": "IMPLEMENTED (Clang JSON AST + signed/unsigned fixed-width bit-vector overflow checks)",
        },
        "solvers": {
            "z3": "IMPLEMENTED (primary backend, SMT-LIB2 export, proof DAG extraction)",
            "cvc5": "PLANNED (Phase 4)",
        },
        "verification_features": {
            "preconditions_and_vacuity_check": "IMPLEMENTED",
            "postconditions": "IMPLEMENTED",
            "runtime_safety_div_mod_bounds": "IMPLEMENTED",
            "short_circuit_safety_guards": "IMPLEMENTED",
            "fixed_width_integer_overflow": "IMPLEMENTED (Go + C++ signed & unsigned bit-vectors)",
            "ieee754_float64_mode": "IMPLEMENTED (opt-in --float-mode ieee754)",
            "inductive_loop_invariants": "IMPLEMENTED",
            "bounded_loop_unrolling": "IMPLEMENTED (explicitly BOUNDED_VERIFIED)",
            "termination_decreases": "IMPLEMENTED",
            "function_contract_composition": "IMPLEMENTED",
            "old_state_and_modifies_frame": "IMPLEMENTED",
            "quantifiers_forall_exists": "IMPLEMENTED",
            "isolated_counterexample_replay": "IMPLEMENTED",
            "smtlib2_export": "IMPLEMENTED",
            "proof_dag_structural_checker": "IMPLEMENTED (explicitly reports trusted rules)",
            "minimal_machine_code_translation_validator": "IMPLEMENTED (restricted 64-bit register ISA)",
            "mcp_stdio_server": "IMPLEMENTED (algo-qed mcp)",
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
    p_verify.add_argument(
        "--float-mode", choices=("real", "ieee754"), default="real", help="Floating-point theory."
    )
    p_verify.add_argument(
        "--overflow-mode",
        choices=("auto", "ub", "wrap", "strict"),
        default="auto",
        help="Fixed-width overflow semantics: auto (C++=ub, Go=wrap), ub, wrap, or strict.",
    )
    p_verify.add_argument(
        "--check-proofs", action="store_true", help="Extract and structurally check Z3 proof DAGs."
    )
    p_verify.add_argument(
        "--strict",
        action="store_true",
        help="Strict CI mode: exit nonzero on BOUNDED_VERIFIED (3) or when no contracted functions are found (2).",
    )
    p_verify.set_defaults(func=_cmd_verify)

    p_asm = sub.add_parser(
        "validate-asm",
        help="Compile a pure-integer Python function to the minimal 64-bit ISA and prove equivalence.",
    )
    p_asm.add_argument("target", help="Path to a Python file.")
    p_asm.add_argument("--function", "-f", required=True, help="Function name to validate.")
    p_asm.add_argument("--timeout", type=int, default=5000, help="Solver timeout in ms.")
    p_asm.set_defaults(func=_cmd_validate_asm)

    p_explain = sub.add_parser("explain", help="Explain a saved JSON verification report.")
    p_explain.add_argument("report", help="Path to JSON verification report.")
    p_explain.set_defaults(func=_cmd_explain)

    p_replay = sub.add_parser("replay", help="Replay a saved counterexample in an isolated sandbox.")
    p_replay.add_argument("counterexample", help="Path to counterexample JSON file.")
    p_replay.add_argument("--timeout", type=int, default=2000, help="Replay timeout in ms.")
    p_replay.set_defaults(func=_cmd_replay)

    p_caps = sub.add_parser("capabilities", help="Display implemented vs planned capabilities.")
    p_caps.set_defaults(func=_cmd_capabilities)

    p_mcp = sub.add_parser("mcp", help="Run the ALGO(qed) stdio MCP server (JSON-RPC 2.0).")
    p_mcp.set_defaults(func=_cmd_mcp)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
