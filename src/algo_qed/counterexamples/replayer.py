"""Isolated concrete counterexample replayer."""

from __future__ import annotations

from typing import Any

from algo_qed.counterexamples.model import Counterexample
from algo_qed.ir.statements import FunctionIR
from algo_qed.security.sandbox import run_isolated_python


def _strip_decorators_for_replay(func_source: str) -> str:
    """Keep function definition while removing unsupported import dependencies."""
    lines = func_source.splitlines()
    # Keep lines starting from def / decorator
    cleaned: list[str] = []
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("@"):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


def replay_counterexample(
    func_ir: FunctionIR,
    counterexample: Counterexample,
    timeout_s: float = 2.0,
) -> Counterexample:
    """Attempt to concretely replay a counterexample in an isolated subprocess.

    Updates `counterexample.confirmed`, `actual`, `reproduction_status`, and
    `reproduction_note`. Never executes in the host process.
    """
    if func_ir.language != "python" or func_ir.is_method or not func_ir.source.strip():
        counterexample.reproduction_status = "ABSTRACT"
        counterexample.reproduction_note = (
            "Concrete replay skipped (only standalone Python functions are replayed)."
        )
        return counterexample

    # Only replay when all positional params have concrete JSON-serializable values
    args: list[Any] = []
    for param in func_ir.params:
        if param.name not in counterexample.inputs:
            counterexample.reproduction_status = "ABSTRACT"
            counterexample.reproduction_note = (
                f"Missing concrete value for parameter '{param.name}'."
            )
            return counterexample
        val = counterexample.inputs[param.name]
        if not isinstance(val, (int, float, bool, str, list, tuple, dict)) and val is not None:
            counterexample.reproduction_status = "ABSTRACT"
            counterexample.reproduction_note = (
                f"Non-primitive value for parameter '{param.name}': {val!r}"
            )
            return counterexample
        args.append(val)

    replay_source = _strip_decorators_for_replay(func_ir.source)
    outcome = run_isolated_python(
        {"source": replay_source, "function": func_ir.name, "args": args},
        timeout_s=timeout_s,
    )

    if outcome.get("ok"):
        counterexample.actual = outcome.get("result")
        counterexample.confirmed = True
        counterexample.reproduction_status = "CONFIRMED"
        counterexample.reproduction_note = "Counterexample reproduced in isolated subprocess."
    elif "exception" in outcome:
        counterexample.actual = f"{outcome['exception']}: {outcome.get('error', '')}"
        counterexample.confirmed = True
        counterexample.reproduction_status = "CONFIRMED"
        counterexample.reproduction_note = (
            f"Exception reproduced in isolated subprocess: {outcome['exception']}"
        )
    else:
        counterexample.reproduction_status = "ERROR"
        counterexample.reproduction_note = outcome.get("error", "Replay failed")

    return counterexample
