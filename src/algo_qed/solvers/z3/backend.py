"""Z3 SMT solver backend for ALGO(qed)."""

from __future__ import annotations

import time
from fractions import Fraction
from typing import Any

import z3

from algo_qed.semantics.status import SolverStatus
from algo_qed.solvers.base import SolverBackend, SolverConfig, SolverResult


def _decode_z3_value(val: z3.ExprRef) -> Any:
    """Convert a concrete Z3 model value into a Python primitive."""
    if val is None:
        return None
    if z3.is_true(val):
        return True
    if z3.is_false(val):
        return False
    if z3.is_int_value(val):
        return val.as_long()
    if z3.is_rational_value(val):
        frac = Fraction(val.numerator_as_long(), val.denominator_as_long())
        return float(frac)
    if z3.is_string_value(val):
        return val.as_string()
    if z3.is_bv_value(val):
        return val.as_signed_long()
    if z3.is_algebraic_value(val):
        return str(val.approx(10))
    return str(val)


class Z3Backend(SolverBackend):
    """Primary mathematical verification backend powered by Z3."""

    name = "z3"

    def __init__(self, default_config: SolverConfig | None = None) -> None:
        self.default_config = default_config or SolverConfig()

    def version(self) -> str:
        return z3.get_version_string()

    def check_sat(
        self,
        assumptions: list[Any],
        config: SolverConfig | None = None,
        symbol_names: dict[str, Any] | None = None,
        export_smtlib: bool = False,
    ) -> SolverResult:
        cfg = config or self.default_config
        solver = z3.Solver()
        solver.set("timeout", int(cfg.timeout_ms))
        solver.set("random_seed", int(cfg.random_seed))

        if cfg.memory_limit_mb > 0:
            # Z3 expects MB limit via global/context parameter when supported
            try:
                solver.set("rlimit", max(100_000, cfg.timeout_ms * 1000))
            except z3.Z3Exception:
                pass

        start = time.perf_counter()
        try:
            for constraint in assumptions:
                if constraint is not None:
                    solver.add(constraint)

            smtlib = ""
            if export_smtlib:
                try:
                    smtlib = solver.to_smt2()
                except z3.Z3Exception:
                    smtlib = ""

            result = solver.check()
            elapsed_ms = (time.perf_counter() - start) * 1000.0

            if result == z3.unsat:
                return SolverResult(
                    status=SolverStatus.UNSAT,
                    smtlib=smtlib,
                    elapsed_ms=elapsed_ms,
                    solver_name=self.name,
                    solver_version=self.version(),
                )

            if result == z3.sat:
                model_dict: dict[str, Any] = {}
                if cfg.produce_models:
                    model = solver.model()
                    if symbol_names:
                        for name, sym in symbol_names.items():
                            try:
                                eval_val = model.eval(sym, model_completion=True)
                                model_dict[name] = _decode_z3_value(eval_val)
                            except z3.Z3Exception:
                                pass
                    else:
                        for decl in model.decls():
                            if decl.arity() == 0:
                                model_dict[decl.name()] = _decode_z3_value(model[decl])
                return SolverResult(
                    status=SolverStatus.SAT,
                    model=model_dict,
                    smtlib=smtlib,
                    elapsed_ms=elapsed_ms,
                    solver_name=self.name,
                    solver_version=self.version(),
                )

            reason = solver.reason_unknown()
            return SolverResult(
                status=SolverStatus.UNKNOWN,
                reason_unknown=reason,
                smtlib=smtlib,
                elapsed_ms=elapsed_ms,
                solver_name=self.name,
                solver_version=self.version(),
            )
        except z3.Z3Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return SolverResult(
                status=SolverStatus.ERROR,
                error_message=str(exc),
                elapsed_ms=elapsed_ms,
                solver_name=self.name,
                solver_version=self.version(),
            )
