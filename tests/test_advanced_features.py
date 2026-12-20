"""Tests for IEEE 754 float64 mode, proof DAG checker, Go frontend,
machine-code translation validator, and differential Python semantics.
"""

from pathlib import Path

import pytest
import z3

from algo_qed import VerificationStatus, verify_file, verify_source
from algo_qed.frontends.python import PythonFrontend
from algo_qed.machine import Instruction, compile_ir_to_asm, validate_translation
from algo_qed.proofs import check_smtlib_proof
from algo_qed.semantics.python_semantics import (
    py_abs,
    py_floor_div,
    py_max,
    py_min,
    py_mod,
    py_normalize_index,
)


def test_real_go_frontend_and_int32_overflow_detection():
    go_file = Path(__file__).resolve().parent.parent / "examples" / "go_math.go"
    # With strict overflow-prevention mode, signed int32 overflow is caught directly
    reports = verify_file(go_file, overflow_mode="strict")
    by_name = {r.function_name: r for r in reports}

    assert by_name["DoubleSafe"].status == VerificationStatus.VERIFIED
    assert by_name["SafeAdd"].status == VerificationStatus.VERIFIED
    assert by_name["DoubleOverflowBug"].status == VerificationStatus.DISPROVEN
    assert by_name["DoubleOverflowBug"].counterexamples[0].inputs["x"] >= 1073741824
    assert by_name["DivUnsafe"].status == VerificationStatus.DISPROVEN

    # Under exact Go spec (overflow_mode="auto" -> wrap), signed wraparound is defined (not UB)
    auto_reports = {r.function_name: r for r in verify_file(go_file, overflow_mode="auto")}
    assert auto_reports["DoubleOverflowBug"].status == VerificationStatus.VERIFIED


def test_ieee754_float64_catches_rounding_discrepancy():
    # Under exact real arithmetic: 0.1 + 0.2 == 0.3 is VERIFIED
    real_rep = verify_source(
        '''
@ensures("result == 0.3")
def add_real() -> float:
    return 0.1 + 0.2
''',
        float_mode="real",
    )[0]
    assert real_rep.status == VerificationStatus.VERIFIED

    # Under bit-precise IEEE 754 Float64: 0.1 + 0.2 != 0.3 -> DISPROVEN!
    ieee_rep = verify_source(
        '''
@ensures("result == 0.3")
def add_ieee() -> float:
    return 0.1 + 0.2
''',
        float_mode="ieee754",
    )[0]
    assert ieee_rep.status == VerificationStatus.DISPROVEN


def test_proof_certificate_checker_on_smtlib_export():
    rep = verify_source(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def double_p(x: int) -> int:
    return x + x
''',
        export_smtlib=True,
    )[0]
    assert rep.status == VerificationStatus.VERIFIED
    assert rep.artifact is not None
    # Pick the postcondition obligation's SMT-LIB2 formula
    post_ob = next(o for o in rep.obligations if o.property_type.value == "postcondition")
    assert post_ob.smtlib
    res = check_smtlib_proof(post_ob.smtlib)
    assert res.verified is True
    assert res.concludes_false is True
    assert res.all_asserted_matched is True
    assert res.node_count > 0
    assert len(res.certificate_hash) == 64


def test_machine_code_translation_validator_equivalence_and_divergence():
    src = '''
def abs_val(x: int) -> int:
    if x < 0:
        return -x
    else:
        return x

def double_val(x: int) -> int:
    return x * 2
'''
    mod = PythonFrontend().parse_source(src)
    by_name = {f.name: f for f in mod.functions}

    res_abs = validate_translation(by_name["abs_val"])
    assert res_abs.equivalent is True
    assert res_abs.status == "EQUIVALENT"

    res_double = validate_translation(by_name["double_val"])
    assert res_double.equivalent is True
    assert res_double.status == "EQUIVALENT"

    # Inject a deliberate miscompilation bug: replace IMUL with ADD
    buggy_asm = [
        Instruction("ADD", ins.dst, ins.src) if ins.op == "IMUL" else ins
        for ins in compile_ir_to_asm(by_name["double_val"])
    ]
    res_buggy = validate_translation(by_name["double_val"], instructions=buggy_asm)
    assert res_buggy.equivalent is False
    assert res_buggy.status == "DIVERGENT"
    assert res_buggy.source_value != res_buggy.machine_value


@pytest.mark.parametrize("a", [-17, -7, -3, -1, 0, 1, 3, 7, 17])
@pytest.mark.parametrize("b", [-5, -3, -1, 1, 3, 5])
def test_differential_python_floor_div_and_mod(a: int, b: int):
    z_q = z3.simplify(py_floor_div(z3.IntVal(a), z3.IntVal(b)))
    z_r = z3.simplify(py_mod(z3.IntVal(a), z3.IntVal(b)))
    assert z_q.as_long() == a // b
    assert z_r.as_long() == a % b


def test_differential_helpers():
    for x in (-100, -1, 0, 1, 100):
        assert z3.simplify(py_abs(z3.IntVal(x))).as_long() == abs(x)
    for a, b in ((-5, 3), (3, -5), (0, 0), (10, 2)):
        assert z3.simplify(py_min([z3.IntVal(a), z3.IntVal(b)])).as_long() == min(a, b)
        assert z3.simplify(py_max([z3.IntVal(a), z3.IntVal(b)])).as_long() == max(a, b)
    for idx in range(-5, 5):
        expected = idx + 5 if idx < 0 else idx
        assert z3.simplify(py_normalize_index(z3.IntVal(idx), z3.IntVal(5))).as_long() == expected
