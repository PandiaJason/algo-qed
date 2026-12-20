"""Human-readable and JSON formatters for ALGO(qed) verification reports."""

from __future__ import annotations

from algo_qed.__version__ import PRODUCT_NAME, SYMBOL
from algo_qed.reporting.models import VerificationReport
from algo_qed.semantics.status import VerificationStatus

_DIVIDER = "─" * 32


def format_report_text(report: VerificationReport) -> str:
    """Format a VerificationReport in ALGO(qed)'s clean terminal layout."""
    lines: list[str] = [
        PRODUCT_NAME,
        _DIVIDER,
        f"Function: {report.function_name}",
        "",
    ]

    if report.status == VerificationStatus.DISPROVEN and report.counterexamples:
        cex = report.counterexamples[0]
        lines.append(f"Status: {report.status.value}")
        lines.append("")
        lines.append("Violated contract:")
        lines.append(f"    {cex.violated_contract}")
        lines.append("")
        lines.append("Counterexample:")
        if cex.inputs:
            for k, v in cex.inputs.items():
                lines.append(f"    {k} = {v!r}")
        else:
            lines.append("    (no input variables)")
        if cex.expected is not None:
            lines.append("")
            lines.append(f"Expected result: {cex.expected!r}")
        if cex.actual is not None:
            lines.append(f"Actual result:   {cex.actual!r}")
        lines.append("")
        lines.append(f"Reproduction:    {cex.reproduction_status}")
        if cex.location is not None:
            lines.append("")
            lines.append("Location:")
            lines.append(f"    {cex.location.format_short()}")
        elif report.file_path:
            lines.append("")
            lines.append("Location:")
            lines.append(f"    {report.file_path}:{report.line}")
        return "\n".join(lines)

    lines.append(f"{'Precondition satisfiability':<28} {report.precondition_status.value}")
    lines.append(f"{'Postcondition':<28} {report.postcondition_status.value}")
    if report.invariant_status is not None:
        lines.append(f"{'Invariants':<28} {report.invariant_status.value}")
    if report.frame_status is not None:
        lines.append(f"{'Frame condition':<28} {report.frame_status.value}")
    lines.append(f"{'Runtime safety':<28} {report.runtime_safety_status.value}")
    lines.append(f"{'Termination':<28} {report.termination_status.value}")
    lines.append("")

    if report.status == VerificationStatus.VERIFIED:
        lines.append(f"Overall status: VERIFIED {SYMBOL}")
    elif report.status == VerificationStatus.BOUNDED_VERIFIED:
        bound_val = report.bounds.get("max_loop_unroll", "?")
        lines.append(f"Overall status: BOUNDED_VERIFIED (loop bound: {bound_val})")
    else:
        lines.append(f"Overall status: {report.status.value}")

    if report.error_message:
        lines.append("")
        lines.append(f"Details: {report.error_message}")
    elif report.status in (
        VerificationStatus.UNSUPPORTED,
        VerificationStatus.INCONCLUSIVE,
        VerificationStatus.INVALID_CONTRACT,
        VerificationStatus.ERROR,
    ):
        reasons = [o.reason for o in report.obligations if o.reason]
        if reasons:
            lines.append("")
            lines.append("Details:")
            for r in reasons[:5]:
                lines.append(f"    - {r}")

    return "\n".join(lines)
