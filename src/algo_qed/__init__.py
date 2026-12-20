"""ALGO(qed) — Universal Formal Software Verification Engine.

Beyond testing. Towards proof. ∎
"""

from algo_qed.__version__ import PRODUCT_NAME, SYMBOL, TAGLINE, __version__
from algo_qed.api import (
    explain_report,
    replay_saved_counterexample,
    verify,
    verify_directory,
    verify_file,
    verify_source,
)
from algo_qed.contracts import (
    contract,
    decreases,
    ensures,
    exists,
    forall,
    implies,
    invariant,
    modifies,
    old,
    qed_assert,
    raises,
    requires,
)
from algo_qed.counterexamples import Counterexample
from algo_qed.proofs import ProofArtifact
from algo_qed.reporting import VerificationReport
from algo_qed.semantics import ObligationStatus, PropertyType, SolverStatus, VerificationStatus
from algo_qed.symbolic import SymbolicLimits

__all__ = [
    "Counterexample",
    "ObligationStatus",
    "PRODUCT_NAME",
    "ProofArtifact",
    "PropertyType",
    "SYMBOL",
    "SolverStatus",
    "SymbolicLimits",
    "TAGLINE",
    "VerificationReport",
    "VerificationStatus",
    "__version__",
    "contract",
    "decreases",
    "ensures",
    "exists",
    "explain_report",
    "forall",
    "implies",
    "invariant",
    "modifies",
    "old",
    "qed_assert",
    "raises",
    "replay_saved_counterexample",
    "requires",
    "verify",
    "verify_directory",
    "verify_file",
    "verify_source",
]
