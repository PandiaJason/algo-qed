"""Verification condition generation and orchestration."""

from __future__ import annotations

from algo_qed.verification.obligations import ProofObligation

__all__ = [
    "ProofObligation",
    "VCGResult",
    "VerificationConditionGenerator",
    "Verifier",
]


def __getattr__(name: str):
    if name in ("VCGResult", "VerificationConditionGenerator"):
        from algo_qed.verification.vcg import VCGResult, VerificationConditionGenerator

        return VCGResult if name == "VCGResult" else VerificationConditionGenerator
    if name == "Verifier":
        from algo_qed.verification.verifier import Verifier

        return Verifier
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
