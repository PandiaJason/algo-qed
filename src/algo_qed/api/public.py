"""Clean, minimal public API for ALGO(qed)."""

from __future__ import annotations

import inspect
import json
import textwrap
from pathlib import Path
from typing import Any, Callable

from algo_qed.contracts.decorators import get_contract
from algo_qed.counterexamples.model import Counterexample
from algo_qed.diagnostics.errors import ALGOQedError, InvalidContractError, UnsupportedSyntaxError
from algo_qed.frontends.python import PythonFrontend
from algo_qed.ir.statements import FunctionIR, ModuleIR
from algo_qed.reporting.models import VerificationReport
from algo_qed.security.sandbox import run_isolated_python, validate_source_file
from algo_qed.semantics.status import VerificationStatus
from algo_qed.symbolic.limits import SymbolicLimits
from algo_qed.verification.verifier import Verifier


def _make_verifier(
    solver: str = "z3",
    timeout_ms: int = 10_000,
    max_paths: int = 128,
    max_loop_unroll: int = 16,
    max_recursion_depth: int = 8,
    export_smtlib: bool = False,
    confirm_counterexamples: bool = True,
    float_mode: str = "real",
    overflow_mode: str = "auto",
) -> Verifier:
    limits = SymbolicLimits(
        max_paths=max_paths,
        max_loop_unroll=max_loop_unroll,
        max_recursion_depth=max_recursion_depth,
        solver_timeout_ms=timeout_ms,
        float_mode=float_mode,
        overflow_mode=overflow_mode,
    )
    return Verifier(
        solver_name=solver,
        limits=limits,
        export_smtlib=export_smtlib,
        confirm_counterexamples=confirm_counterexamples,
    )


def verify(
    target: Callable[..., Any],
    *,
    solver: str = "z3",
    timeout_ms: int = 10_000,
    max_paths: int = 128,
    max_loop_unroll: int = 16,
    max_recursion_depth: int = 8,
    export_smtlib: bool = False,
    confirm_counterexamples: bool = True,
) -> VerificationReport:
    """Formally verify a decorated Python function.

    Reads the function's source code statically via `inspect.getsource` without
    calling the function during verification.
    """
    func_name = getattr(target, "__name__", repr(target))
    try:
        source_file = inspect.getsourcefile(target) or "<string>"
        raw_source = inspect.getsource(target)
        source = textwrap.dedent(raw_source)
    except (OSError, TypeError) as exc:
        return VerificationReport(
            function_name=func_name,
            status=VerificationStatus.ERROR,
            error_message=f"Could not retrieve source code for '{func_name}': {exc}",
        )

    frontend = PythonFrontend()
    try:
        module = frontend.parse_source(source, file_path=source_file)
    except InvalidContractError as exc:
        return VerificationReport(
            function_name=func_name,
            status=VerificationStatus.INVALID_CONTRACT,
            file_path=source_file,
            error_message=str(exc),
        )
    except UnsupportedSyntaxError as exc:
        return VerificationReport(
            function_name=func_name,
            status=VerificationStatus.UNSUPPORTED,
            file_path=source_file,
            error_message=str(exc),
        )

    # Find matching FunctionIR
    target_ir: FunctionIR | None = None
    known: dict[str, FunctionIR] = {}
    for fn in module.functions:
        known[fn.name] = fn
        if fn.name == func_name:
            target_ir = fn

    if target_ir is None:
        return VerificationReport(
            function_name=func_name,
            status=VerificationStatus.ERROR,
            file_path=source_file,
            error_message=f"Function '{func_name}' not found in parsed module AST.",
        )

    # Ensure line numbers reflect the original file if available
    try:
        _, start_line = inspect.getsourcelines(target)
        offset = start_line - 1
        if offset > 0:
            from dataclasses import replace

            from algo_qed.ir.locations import SourceLocation

            shifted_loc = SourceLocation(
                file=source_file,
                line=target_ir.location.line + offset,
                col=target_ir.location.col,
            )
            target_ir = replace(target_ir, location=shifted_loc)
    except (OSError, TypeError):
        pass

    verifier = _make_verifier(
        solver=solver,
        timeout_ms=timeout_ms,
        max_paths=max_paths,
        max_loop_unroll=max_loop_unroll,
        max_recursion_depth=max_recursion_depth,
        export_smtlib=export_smtlib,
        confirm_counterexamples=confirm_counterexamples,
    )
    return verifier.verify_function(target_ir, known_functions=known)


def verify_source(
    source: str,
    *,
    function: str | None = None,
    file_path: str = "<string>",
    solver: str = "z3",
    timeout_ms: int = 10_000,
    max_paths: int = 128,
    max_loop_unroll: int = 16,
    max_recursion_depth: int = 8,
    export_smtlib: bool = False,
    confirm_counterexamples: bool = True,
    only_contracted: bool = False,
    float_mode: str = "real",
) -> list[VerificationReport]:
    """Statically parse and verify Python source code without importing or executing it."""
    frontend = PythonFrontend()
    try:
        module: ModuleIR = frontend.parse_source(source, file_path=file_path)
    except InvalidContractError as exc:
        return [
            VerificationReport(
                function_name=function or "<module>",
                status=VerificationStatus.INVALID_CONTRACT,
                file_path=file_path,
                error_message=str(exc),
            )
        ]
    except UnsupportedSyntaxError as exc:
        return [
            VerificationReport(
                function_name=function or "<module>",
                status=VerificationStatus.UNSUPPORTED,
                file_path=file_path,
                error_message=str(exc),
            )
        ]

    all_funcs: list[FunctionIR] = list(module.functions)
    for cls in module.classes:
        all_funcs.extend(cls.methods)

    known = {fn.name: fn for fn in all_funcs if not fn.is_method}

    selected: list[FunctionIR] = []
    for fn in all_funcs:
        if function is not None and fn.name != function:
            continue
        has_contract = bool(
            fn.contract.requires
            or fn.contract.ensures
            or fn.contract.invariants
            or fn.contract.decreases
            or fn.contract.modifies
            or fn.contract.raises
        )
        if only_contracted and not has_contract:
            continue
        if function is None and not only_contracted and not has_contract:
            continue
        selected.append(fn)

    if function is not None and not selected:
        return [
            VerificationReport(
                function_name=function,
                status=VerificationStatus.ERROR,
                file_path=file_path,
                error_message=f"Function '{function}' not found in {file_path}",
            )
        ]

    verifier = _make_verifier(
        solver=solver,
        timeout_ms=timeout_ms,
        max_paths=max_paths,
        max_loop_unroll=max_loop_unroll,
        max_recursion_depth=max_recursion_depth,
        export_smtlib=export_smtlib,
        confirm_counterexamples=confirm_counterexamples,
        float_mode=float_mode,
    )
    return [verifier.verify_function(fn, known_functions=known) for fn in selected]


def verify_file(
    path: str | Path,
    *,
    function: str | None = None,
    solver: str = "z3",
    timeout_ms: int = 10_000,
    max_paths: int = 128,
    max_loop_unroll: int = 16,
    max_recursion_depth: int = 8,
    export_smtlib: bool = False,
    confirm_counterexamples: bool = True,
    float_mode: str = "real",
    overflow_mode: str = "auto",
) -> list[VerificationReport]:
    """Verify all contracted functions (or a named function) in a Python or Go source file."""
    resolved = validate_source_file(path)
    source = resolved.read_text(encoding="utf-8")
    if resolved.suffix == ".go":
        return verify_go_source(
            source,
            function=function,
            file_path=str(resolved),
            solver=solver,
            timeout_ms=timeout_ms,
            export_smtlib=export_smtlib,
            float_mode=float_mode,
            overflow_mode=overflow_mode,
        )
    if resolved.suffix in (".cpp", ".cc", ".cxx", ".hpp"):
        return verify_cpp_source(
            source,
            function=function,
            file_path=str(resolved),
            solver=solver,
            timeout_ms=timeout_ms,
            export_smtlib=export_smtlib,
            float_mode=float_mode,
            overflow_mode=overflow_mode,
        )
    return verify_source(
        source,
        function=function,
        file_path=str(resolved),
        solver=solver,
        timeout_ms=timeout_ms,
        max_paths=max_paths,
        max_loop_unroll=max_loop_unroll,
        max_recursion_depth=max_recursion_depth,
        export_smtlib=export_smtlib,
        confirm_counterexamples=confirm_counterexamples,
        float_mode=float_mode,
    )


def verify_go_source(
    source: str,
    *,
    function: str | None = None,
    file_path: str = "<string>.go",
    solver: str = "z3",
    timeout_ms: int = 10_000,
    export_smtlib: bool = False,
    float_mode: str = "real",
    overflow_mode: str = "auto",
) -> list[VerificationReport]:
    """Parse and formally verify Go source code using Go's `go/parser` and Z3 bit-vectors."""
    from algo_qed.frontends.go import GoFrontend

    frontend = GoFrontend()
    try:
        module = frontend.parse_source(source, file_path=file_path)
    except Exception as exc:
        return [
            VerificationReport(
                function_name=function or "<go_module>",
                status=VerificationStatus.UNSUPPORTED,
                language="go",
                file_path=file_path,
                error_message=str(exc),
            )
        ]

    selected = [
        fn
        for fn in module.functions
        if (function is None or fn.name == function)
        and (function is not None or fn.contract.requires or fn.contract.ensures)
    ]
    if function is not None and not selected:
        return [
            VerificationReport(
                function_name=function,
                status=VerificationStatus.ERROR,
                language="go",
                file_path=file_path,
                error_message=f"Go function '{function}' not found in {file_path}",
            )
        ]

    verifier = _make_verifier(
        solver=solver,
        timeout_ms=timeout_ms,
        export_smtlib=export_smtlib,
        confirm_counterexamples=False,
        float_mode=float_mode,
        overflow_mode=overflow_mode,
    )
    known = {fn.name: fn for fn in module.functions}
    return [verifier.verify_function(fn, known_functions=known) for fn in selected]


def verify_cpp_source(
    source: str,
    *,
    function: str | None = None,
    file_path: str = "<string>.cpp",
    solver: str = "z3",
    timeout_ms: int = 10_000,
    export_smtlib: bool = False,
    float_mode: str = "real",
    overflow_mode: str = "auto",
) -> list[VerificationReport]:
    """Parse and formally verify C++ source code using Clang JSON AST and Z3 bit-vectors."""
    from algo_qed.frontends.cpp import CppFrontend

    frontend = CppFrontend()
    try:
        module = frontend.parse_source(source, file_path=file_path)
    except Exception as exc:
        return [
            VerificationReport(
                function_name=function or "<cpp_module>",
                status=VerificationStatus.UNSUPPORTED,
                language="cpp",
                file_path=file_path,
                error_message=str(exc),
            )
        ]

    selected = [
        fn
        for fn in module.functions
        if (function is None or fn.name == function)
        and (function is not None or fn.contract.requires or fn.contract.ensures)
    ]
    if function is not None and not selected:
        return [
            VerificationReport(
                function_name=function,
                status=VerificationStatus.ERROR,
                language="cpp",
                file_path=file_path,
                error_message=f"C++ function '{function}' not found in {file_path}",
            )
        ]

    verifier = _make_verifier(
        solver=solver,
        timeout_ms=timeout_ms,
        export_smtlib=export_smtlib,
        confirm_counterexamples=False,
        float_mode=float_mode,
        overflow_mode=overflow_mode,
    )
    known = {fn.name: fn for fn in module.functions}
    return [verifier.verify_function(fn, known_functions=known) for fn in selected]


def verify_directory(
    directory: str | Path,
    *,
    solver: str = "z3",
    timeout_ms: int = 10_000,
    max_paths: int = 128,
    max_loop_unroll: int = 16,
    max_recursion_depth: int = 8,
    export_smtlib: bool = False,
    confirm_counterexamples: bool = True,
    float_mode: str = "real",
    overflow_mode: str = "auto",
) -> list[VerificationReport]:
    """Recursively verify all Python files in a directory."""
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise ALGOQedError(f"Directory not found: {root}")
    reports: list[VerificationReport] = []
    for py_file in sorted(root.rglob("*.py")):
        reports.extend(
            verify_file(
                py_file,
                solver=solver,
                timeout_ms=timeout_ms,
                max_paths=max_paths,
                max_loop_unroll=max_loop_unroll,
                max_recursion_depth=max_recursion_depth,
                export_smtlib=export_smtlib,
                confirm_counterexamples=confirm_counterexamples,
                float_mode=float_mode,
                overflow_mode=overflow_mode,
            )
        )
    return reports


def explain_report(report_path: str | Path) -> str:
    """Produce a clear human-readable explanation of a saved JSON verification report."""
    data = json.loads(Path(report_path).read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else [data]
    lines: list[str] = []
    for item in items:
        fn = item.get("function", "<unknown>")
        status = item.get("status", "UNKNOWN")
        kind = item.get("correctness_kind", "unknown")
        lines.append(f"Function: {fn}")
        lines.append(f"Status:   {status} ({kind} correctness)")
        summary = item.get("summary", {})
        if summary:
            lines.append("Summary:")
            for k, v in summary.items():
                if v is not None:
                    lines.append(f"  - {k}: {v}")
        cexs = item.get("counterexamples", [])
        if cexs:
            lines.append("Counterexamples:")
            for c in cexs:
                lines.append(
                    f"  - Violated '{c.get('violated_contract')}' with inputs={c.get('inputs')} "
                    f"[{c.get('reproduction_status', 'ABSTRACT')}]"
                )
        lines.append("")
    return "\n".join(lines).strip()


def replay_saved_counterexample(path: str | Path, timeout_s: float = 2.0) -> dict[str, Any]:
    """Replay a saved counterexample JSON file in an isolated subprocess."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    source_file = data.get("file")
    source = data.get("source")
    if source is None and source_file:
        source = validate_source_file(source_file).read_text(encoding="utf-8")
    if not source:
        return {"ok": False, "error": "Counterexample JSON must include 'source' or 'file'."}
    func_name = data.get("function", "")
    args = data.get("args")
    if args is None and isinstance(data.get("inputs"), dict):
        # Extract ordered args from AST signature
        frontend = PythonFrontend()
        module = frontend.parse_source(source, file_path=source_file or "<replay>")
        fn_ir = next((f for f in module.functions if f.name == func_name), None)
        if fn_ir is None:
            return {"ok": False, "error": f"Function '{func_name}' not found in source."}
        args = [data["inputs"].get(p.name) for p in fn_ir.params]
    return run_isolated_python(
        {"source": source, "function": func_name, "args": args or []},
        timeout_s=timeout_s,
    )
