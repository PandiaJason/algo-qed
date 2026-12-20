"""Security utilities for untrusted source handling and isolated execution."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from algo_qed.diagnostics.errors import SecurityError

DEFAULT_MAX_SOURCE_BYTES = 1_048_576  # 1 MiB


def validate_source_file(path: str | Path, max_bytes: int = DEFAULT_MAX_SOURCE_BYTES) -> Path:
    """Validate that a source file exists, is a regular file, and is within size limits."""
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists():
        raise SecurityError(f"Source file not found: {resolved}")
    if not resolved.is_file():
        raise SecurityError(f"Expected a regular file, got: {resolved}")
    size = resolved.stat().st_size
    if size > max_bytes:
        raise SecurityError(
            f"Source file exceeds maximum allowed size ({size} > {max_bytes} bytes): {resolved}"
        )
    return resolved


def run_isolated_python(
    payload: dict[str, Any],
    timeout_s: float = 2.0,
) -> dict[str, Any]:
    """Execute concrete counterexample replay in an isolated Python subprocess.

    Applies strict timeouts, disables site-packages, passes no ambient environment
    secrets, and restricts builtins inside the runner script.
    """
    runner_code = r'''
import json, sys, resource, types

def _apply_limits():
    try:
        # 2 second CPU cap
        resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    except Exception:
        pass
    try:
        # 128 MiB address space cap (best effort; may fail on macOS)
        resource.setrlimit(resource.RLIMIT_AS, (128 * 1024 * 1024, 128 * 1024 * 1024))
    except Exception:
        pass

_SAFE_BUILTINS = {
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "enumerate": enumerate, "float": float, "int": int, "isinstance": isinstance,
    "len": len, "list": list, "max": max, "min": min, "range": range,
    "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
    "tuple": tuple, "zip": zip, "True": True, "False": False, "None": None,
    "ValueError": ValueError, "TypeError": TypeError, "IndexError": IndexError,
    "KeyError": KeyError, "ZeroDivisionError": ZeroDivisionError,
    "AssertionError": AssertionError, "RuntimeError": RuntimeError,
    "Exception": Exception,
}

def _noop_decorator(*args, **kwargs):
    if len(args) == 1 and callable(args[0]) and not kwargs:
        return args[0]
    def _inner(fn):
        return fn
    return _inner

def _noop_fn(*args, **kwargs):
    return None

def main():
    _apply_limits()
    data = json.loads(sys.stdin.read())
    source = data["source"]
    func_name = data["function"]
    args = data["args"]
    kwargs = data.get("kwargs", {})

    env = {
        "__builtins__": _SAFE_BUILTINS,
        "requires": _noop_decorator,
        "ensures": _noop_decorator,
        "invariant": _noop_decorator,
        "decreases": _noop_decorator,
        "modifies": _noop_decorator,
        "raises": _noop_decorator,
        "contract": _noop_decorator,
        "qed_assert": _noop_fn,
        "qed_invariant": _noop_fn,
        "qed_decreases": _noop_fn,
        "old": lambda x: x,
    }
    try:
        exec(compile(source, "<replay>", "exec"), env, env)
        fn = env.get(func_name)
        if not callable(fn):
            print(json.dumps({"ok": False, "error": f"Function {func_name} not found"}))
            return
        result = fn(*args, **kwargs)
        print(json.dumps({"ok": True, "result": result}))
    except Exception as exc:
        print(json.dumps({"ok": False, "exception": type(exc).__name__, "error": str(exc)}))

if __name__ == "__main__":
    main()
'''
    minimal_env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-c", runner_code],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=minimal_env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Replay timed out after {timeout_s}s"}
    except OSError as exc:
        return {"ok": False, "error": f"Replay subprocess error: {exc}"}

    if proc.returncode != 0 and not proc.stdout.strip():
        return {"ok": False, "error": proc.stderr.strip() or f"Exit code {proc.returncode}"}

    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return {"ok": False, "error": f"Invalid replay output: {proc.stdout.strip()[:200]}"}
