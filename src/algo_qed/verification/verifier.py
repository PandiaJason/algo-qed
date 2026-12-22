"""Top-level Verifier coordinating frontend, VCG, solver, replay, and reporting."""

from __future__ import annotations

import time
from typing import Any

from algo_qed.counterexamples.model import Counterexample
from algo_qed.counterexamples.replayer import replay_counterexample
from algo_qed.diagnostics.errors import InvalidContractError, UnsupportedSyntaxError
from algo_qed.ir.statements import FunctionIR
from algo_qed.proofs.artifacts import ProofArtifact, sha256_text
from algo_qed.reporting.models import VerificationReport
from algo_qed.semantics.status import ObligationStatus, PropertyType, VerificationStatus
from algo_qed.solvers import SolverBackend, SolverConfig, get_solver_backend
from algo_qed.symbolic.limits import SymbolicLimits
from algo_qed.verification.obligations import ProofObligation
from algo_qed.verification.vcg import VerificationConditionGenerator


def _aggregate_property(
    obligations: list[ProofObligation],
    prop_types: tuple[PropertyType, ...],
    default: ObligationStatus,
) -> ObligationStatus:
    matching = [o for o in obligations if o.property_type in prop_types]
    if not matching:
        return default
    statuses = {o.status for o in matching}
    for bad in (
        ObligationStatus.DISPROVEN,
        ObligationStatus.FAIL,
        ObligationStatus.ERROR,
        ObligationStatus.UNSUPPORTED,
        ObligationStatus.INCONCLUSIVE,
        ObligationStatus.BOUNDED,
    ):
        if bad in statuses:
            return bad
    if ObligationStatus.PASS in statuses and ObligationStatus.PROVEN not in statuses:
        return ObligationStatus.PASS
    if ObligationStatus.PROVEN in statuses:
        return ObligationStatus.PROVEN
    return default


def _spec_canonical(func: FunctionIR) -> str:
    parts: list[str] = []
    for raw, _, _ in func.contract.requires:
        parts.append(f"requires:{raw.strip()}")
    for raw, _, _ in func.contract.ensures:
        parts.append(f"ensures:{raw.strip()}")
    for raw, _, _ in func.contract.invariants:
        parts.append(f"invariant:{raw.strip()}")
    for raw, _, _ in func.contract.decreases:
        parts.append(f"decreases:{raw.strip()}")
    for m in func.contract.modifies:
        parts.append(f"modifies:{m.strip()}")
    for r in func.contract.raises:
        parts.append(f"raises:{r.strip()}")
    return "\n".join(parts)


class Verifier:
    """Formal verification orchestrator for ALGO(qed)."""

    def __init__(
        self,
        solver_name: str = "z3",
        limits: SymbolicLimits | None = None,
        export_smtlib: bool = False,
        confirm_counterexamples: bool = True,
    ) -> None:
        self.solver_name = solver_name
        self.limits = limits or SymbolicLimits()
        self.export_smtlib = export_smtlib
        self.confirm_counterexamples = confirm_counterexamples
        self.solver: SolverBackend = get_solver_backend(
            solver_name,
            config=SolverConfig(
                timeout_ms=self.limits.solver_timeout_ms,
                memory_limit_mb=self.limits.max_memory_mb,
            ),
        )

    def verify_function(
        self,
        func: FunctionIR,
        known_functions: dict[str, FunctionIR] | None = None,
    ) -> VerificationReport:
        start = time.perf_counter()
        merged_known = dict(known_functions) if known_functions else {}
        for nf in func.nested_functions:
            merged_known[nf.name] = nf
        vcg = VerificationConditionGenerator(
            solver=self.solver,
            limits=self.limits,
            known_functions=merged_known,
            export_smtlib=self.export_smtlib,
        )

        try:
            vcg_result = vcg.verify_function(func)
        except InvalidContractError as exc:
            return VerificationReport(
                function_name=func.name,
                status=VerificationStatus.INVALID_CONTRACT,
                language=func.language,
                file_path=func.location.file,
                line=func.location.line,
                error_message=str(exc),
                elapsed_ms=(time.perf_counter() - start) * 1000.0,
            )
        except UnsupportedSyntaxError as exc:
            return VerificationReport(
                function_name=func.name,
                status=VerificationStatus.UNSUPPORTED,
                language=func.language,
                file_path=func.location.file,
                line=func.location.line,
                error_message=str(exc),
                elapsed_ms=(time.perf_counter() - start) * 1000.0,
            )
        except Exception as exc:
            return VerificationReport(
                function_name=func.name,
                status=VerificationStatus.ERROR,
                language=func.language,
                file_path=func.location.file,
                line=func.location.line,
                error_message=f"Verification error: {exc}",
                elapsed_ms=(time.perf_counter() - start) * 1000.0,
            )

        obligations = vcg_result.obligations
        counterexamples: list[Counterexample] = []

        for ob in obligations:
            if ob.counterexample is not None:
                cex = ob.counterexample
                if self.confirm_counterexamples:
                    replay_counterexample(func, cex)
                counterexamples.append(cex)

        pre_st = _aggregate_property(
            obligations, (PropertyType.PRECONDITION_SAT,), ObligationStatus.PASS
        )
        post_st = _aggregate_property(
            obligations,
            (PropertyType.POSTCONDITION, PropertyType.ASSERTION),
            ObligationStatus.PROVEN if not func.contract.ensures else ObligationStatus.SKIPPED,
        )
        safety_st = _aggregate_property(
            obligations,
            (
                PropertyType.RUNTIME_SAFETY,
                PropertyType.CALL_PRECONDITION,
                PropertyType.EXCEPTION_SAFETY,
            ),
            ObligationStatus.PROVEN,
        )
        term_st = _aggregate_property(
            obligations,
            (PropertyType.TERMINATION, PropertyType.TERMINATION_NON_NEGATIVE),
            ObligationStatus.PROVEN if vcg_result.has_termination_proof else ObligationStatus.INCONCLUSIVE,
        )
        inv_st = (
            _aggregate_property(
                obligations,
                (PropertyType.INVARIANT_INIT, PropertyType.INVARIANT_PRESERVATION),
                ObligationStatus.PROVEN,
            )
            if (func.contract.invariants or any(o.property_type in (PropertyType.INVARIANT_INIT, PropertyType.INVARIANT_PRESERVATION) for o in obligations))
            else None
        )
        frame_st = (
            _aggregate_property(
                obligations,
                (PropertyType.FRAME_CONDITION,),
                ObligationStatus.PROVEN,
            )
            if func.contract.modifies
            else None
        )

        # Determine overall verification status strictly (soundness first!)
        all_statuses = {o.status for o in obligations}
        if vcg_result.vacuous_precondition:
            overall = VerificationStatus.INVALID_CONTRACT
        elif ObligationStatus.DISPROVEN in all_statuses:
            overall = VerificationStatus.DISPROVEN
        elif ObligationStatus.ERROR in all_statuses:
            overall = VerificationStatus.ERROR
        elif vcg_result.has_unsupported or ObligationStatus.UNSUPPORTED in all_statuses:
            overall = VerificationStatus.UNSUPPORTED
        elif ObligationStatus.INCONCLUSIVE in all_statuses:
            overall = VerificationStatus.INCONCLUSIVE
        elif vcg_result.is_bounded or ObligationStatus.BOUNDED in all_statuses:
            overall = VerificationStatus.BOUNDED_VERIFIED
        else:
            overall = VerificationStatus.VERIFIED

        correctness_kind = (
            "bounded"
            if overall == VerificationStatus.BOUNDED_VERIFIED
            else ("total" if vcg_result.has_termination_proof else "partial")
        )

        artifact = ProofArtifact(
            function_name=func.name,
            language=func.language,
            source_hash=sha256_text(func.source),
            spec_hash=sha256_text(_spec_canonical(func)),
            solver_name=self.solver.name,
            solver_version=self.solver.version(),
            status=overall.value,
            partial_or_total=correctness_kind,
            bounds=self.limits.to_dict(),
            assumptions=vcg_result.assumptions,
            obligations=[o.to_dict() for o in obligations],
            smtlib=vcg_result.smtlib_bundle,
            independently_checked=False,
        )

        return VerificationReport(
            function_name=func.name,
            status=overall,
            language=func.language,
            file_path=func.location.file,
            line=func.location.line,
            precondition_status=pre_st,
            postcondition_status=post_st,
            runtime_safety_status=safety_st,
            termination_status=term_st,
            invariant_status=inv_st,
            frame_status=frame_st,
            correctness_kind=correctness_kind,
            obligations=obligations,
            counterexamples=counterexamples,
            assumptions=vcg_result.assumptions,
            bounds=self.limits.to_dict(),
            artifact=artifact,
            elapsed_ms=(time.perf_counter() - start) * 1000.0,
        )
