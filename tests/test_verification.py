"""Core verification, soundness, Python semantics, and counterexample tests."""

from algo_qed import (
    ObligationStatus,
    VerificationStatus,
    verify_file,
    verify_source,
)


def _one(source: str, **kwargs):
    reports = verify_source(source, **kwargs)
    assert len(reports) == 1
    return reports[0]


def test_basic_verified_and_disproven():
    ok = _one(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def double(x: int) -> int:
    return x * 2
'''
    )
    assert ok.status == VerificationStatus.VERIFIED
    assert ok.precondition_status == ObligationStatus.PASS
    assert ok.postcondition_status == ObligationStatus.PROVEN
    assert ok.runtime_safety_status == ObligationStatus.PROVEN
    assert ok.termination_status == ObligationStatus.PROVEN

    bad = _one(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def double_bad(x: int) -> int:
    return x * 3
'''
    )
    assert bad.status == VerificationStatus.DISPROVEN
    assert len(bad.counterexamples) == 1
    cex = bad.counterexamples[0]
    assert cex.inputs["x"] >= 1
    assert cex.confirmed is True
    assert cex.reproduction_status == "CONFIRMED"


def test_contradictory_precondition_detected_as_vacuous():
    rep = _one(
        '''
@requires("x > 5")
@requires("x < 2")
@ensures("result == 999999")
def vacuous(x: int) -> int:
    return 0
'''
    )
    assert rep.status == VerificationStatus.INVALID_CONTRACT
    assert rep.precondition_status == ObligationStatus.FAIL


def test_runtime_safety_division_and_modulo_by_zero():
    bad_div = _one(
        '''
@requires("a >= 0")
@ensures("result >= 0")
def div_unsafe(a: int, b: int) -> int:
    return a // b
'''
    )
    assert bad_div.status == VerificationStatus.DISPROVEN
    assert bad_div.counterexamples[0].inputs["b"] == 0

    good_div = _one(
        '''
@requires("a >= 0")
@requires("b > 0")
@ensures("result >= 0")
def div_safe(a: int, b: int) -> int:
    return a // b
'''
    )
    assert good_div.status == VerificationStatus.VERIFIED


def test_python_floor_division_and_modulo_exact_semantics():
    """Verify exact Python floor division & modulo semantics for negative operands."""
    rep = _one(
        '''
@requires("b != 0")
@ensures("result == a")
def divmod_identity(a: int, b: int) -> int:
    q = a // b
    r = a % b
    return q * b + r
'''
    )
    assert rep.status == VerificationStatus.VERIFIED

    neg_case = _one(
        '''
@ensures("result == -3")
def neg_floor_div() -> int:
    return -7 // 3
'''
    )
    assert neg_case.status == VerificationStatus.VERIFIED

    neg_mod = _one(
        '''
@ensures("result == 2")
def neg_mod_val() -> int:
    return -7 % 3
'''
    )
    assert neg_mod.status == VerificationStatus.VERIFIED

    neg_divisor = _one(
        '''
@ensures("result == -2")
def neg_divisor_mod() -> int:
    return 7 % -3
'''
    )
    assert neg_divisor.status == VerificationStatus.VERIFIED


def test_branch_conditions_and_chained_comparisons():
    rep = _one(
        '''
@requires("lo <= hi")
@ensures("lo <= result <= hi")
def clamp(x: int, lo: int, hi: int) -> int:
    if x < lo:
        return lo
    elif x > hi:
        return hi
    return x
'''
    )
    assert rep.status == VerificationStatus.VERIFIED


def test_sequence_negative_indexing_and_bounds_safety():
    good = _one(
        '''
@requires("len(s) >= 2")
@ensures("len(result) == 1")
def last_char(s: str) -> str:
    return s[-1]
'''
    )
    assert good.status == VerificationStatus.VERIFIED

    bad = _one(
        '''
@requires("len(s) >= 0")
@ensures("len(result) == 1")
def unsafe_first_char(s: str) -> str:
    return s[0]
'''
    )
    assert bad.status == VerificationStatus.DISPROVEN


def test_old_state_and_modifies_frame_condition():
    good = _one(
        '''
@requires("amount > 0")
@requires("self.balance >= amount")
@modifies("self.balance")
@ensures("self.balance == old(self.balance) - amount")
@ensures("self.balance >= 0")
def withdraw(self, amount: int) -> int:
    self.balance = self.balance - amount
    return self.balance
'''
    )
    assert good.status == VerificationStatus.VERIFIED
    assert good.frame_status == ObligationStatus.PROVEN

    bad_frame = _one(
        '''
@modifies("self.balance")
@ensures("result == 0")
def violate_frame(self) -> int:
    self.balance = 0
    self.owner_flag = 1
    return 0
'''
    )
    assert bad_frame.status == VerificationStatus.DISPROVEN
    assert bad_frame.frame_status == ObligationStatus.DISPROVEN


def test_function_contract_composition():
    reports = verify_source(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def helper(x: int) -> int:
    return x + x

@requires("n >= 0")
@ensures("result == n * 4")
def quad(n: int) -> int:
    return helper(helper(n))
'''
    )
    by_name = {r.function_name: r for r in reports}
    assert by_name["helper"].status == VerificationStatus.VERIFIED
    assert by_name["quad"].status == VerificationStatus.VERIFIED

    bad_caller = verify_source(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def pos_double(x: int) -> int:
    return x + x

@ensures("result >= 0")
def bad_call(n: int) -> int:
    return pos_double(n)
'''
    )
    by_name2 = {r.function_name: r for r in bad_caller}
    assert by_name2["bad_call"].status == VerificationStatus.DISPROVEN


def test_inductive_loop_and_bounded_loop_distinction():
    inductive = _one(
        '''
@requires("n >= 0")
@ensures("result == n")
def count_inductive(n: int) -> int:
    i = 0
    while i < n:
        invariant("0 <= i <= n")
        decreases("n - i")
        i = i + 1
    return i
'''
    )
    assert inductive.status == VerificationStatus.VERIFIED
    assert inductive.correctness_kind == "total"

    bounded = _one(
        '''
@requires("n >= 0")
@ensures("result >= 0")
def count_bounded(n: int) -> int:
    i = 0
    while i < n:
        i = i + 1
    return i
'''
    )
    assert bounded.status == VerificationStatus.BOUNDED_VERIFIED
    assert bounded.correctness_kind == "bounded"


def test_unsupported_python_syntax_never_silently_verified():
    rep = _one(
        '''
@ensures("result == 0")
def with_try(x: int) -> int:
    try:
        return x
    except Exception:
        return 0
'''
    )
    assert rep.status == VerificationStatus.UNSUPPORTED


def test_unexpected_exception_flagged_and_declared_allowed():
    unexpected = _one(
        '''
@requires("x >= 0")
@ensures("result >= 0")
def raises_unexpected(x: int) -> int:
    if x == 42:
        raise ValueError("boom")
    return x
'''
    )
    assert unexpected.status == VerificationStatus.DISPROVEN

    declared = _one(
        '''
@requires("x >= 0")
@raises("ValueError")
@ensures("result >= 0")
def raises_declared(x: int) -> int:
    if x == 42:
        raise ValueError("expected")
    return x
'''
    )
    assert declared.status == VerificationStatus.VERIFIED


def test_smtlib_export_and_proof_artifact():
    rep = _one(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def double_art(x: int) -> int:
    return x * 2
''',
        export_smtlib=True,
    )
    assert rep.status == VerificationStatus.VERIFIED
    assert rep.artifact is not None
    assert "(check-sat)" in rep.artifact.smtlib
    assert len(rep.artifact.source_hash) == 64
    assert len(rep.artifact.spec_hash) == 64
    assert rep.artifact.independently_checked is False


def test_quantifier_postcondition():
    rep = _one(
        '''
@requires("x >= 0")
@ensures("forall(y, int, implies(y >= 0, result + y >= x))")
def quant_ok(x: int) -> int:
    return x + 1
'''
    )
    assert rep.status == VerificationStatus.VERIFIED


def test_python_comment_contracts_require_zero_imports():
    reports = verify_source(
        '''
# @requires balance >= 0
# @requires amount >= 0
# @ensures result >= 0
def withdraw_buggy(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance - 1

# @requires balance >= 0
# @requires amount >= 0
# @ensures result >= 0
# @ensures result == balance - amount if amount <= balance else result == balance
def withdraw_fixed(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance
'''
    )
    by_name = {r.function_name: r for r in reports}
    assert by_name["withdraw_buggy"].status == VerificationStatus.DISPROVEN
    assert by_name["withdraw_buggy"].counterexamples[0].inputs == {"balance": 0, "amount": 1}
    assert by_name["withdraw_fixed"].status == VerificationStatus.VERIFIED


def test_tuple_unpacking_and_for_in_seq_loop():
    swap_rep = verify_source(
        '''
# @requires a >= 0
# @requires b >= 0
# @ensures result == old(a) - old(b)
def swap_diff(a: int, b: int) -> int:
    a, b = b, a
    return b - a
'''
    )[0]
    assert swap_rep.status == VerificationStatus.VERIFIED

    seq_rep = verify_source(
        '''
from typing import List

# @ensures result >= 0
def count_items(items: List[int]) -> int:
    total = 0
    for x in items:
        total = total + 1
    return total
'''
    )[0]
    assert seq_rep.status == VerificationStatus.BOUNDED_VERIFIED


def test_list_comprehension_and_reduction_builtins():
    from algo_qed.frontends.python import PythonFrontend
    from algo_qed.symbolic import SymbolicLimits
    from algo_qed.verification import Verifier

    fe = PythonFrontend()
    verifier = Verifier(
        limits=SymbolicLimits(max_loop_unroll=4, max_paths=32, solver_timeout_ms=1500),
        confirm_counterexamples=False,
    )

    def _run(src: str) -> list:
        mod = fe.parse_source(src)
        return [verifier.verify_function(f) for f in mod.functions]

    comp_rep = _run(
        '''
from typing import List

# @ensures len(result) <= len(xs)
def keep_positive(xs: List[int]) -> List[int]:
    return [x for x in xs if x > 0]
'''
    )[0]
    assert comp_rep.status == VerificationStatus.BOUNDED_VERIFIED

    comp_bug_rep = _run(
        '''
from typing import List

# @ensures len(result) >= 0
def div_in_comp(xs: List[int]) -> List[int]:
    return [10 // x for x in xs]
'''
    )[0]
    assert comp_bug_rep.status == VerificationStatus.DISPROVEN

    sum_rep = _run(
        '''
from typing import List

# @ensures result >= 0
def sum_nonneg(xs: List[int]) -> int:
    return sum(abs(x) for x in xs)
'''
    )[0]
    assert sum_rep.status == VerificationStatus.BOUNDED_VERIFIED

    all_any_rep = _run(
        '''
from typing import List

# @ensures result == True or result == False
def all_pos(xs: List[int]) -> bool:
    return all(x > 0 for x in xs)

# @ensures result == True or result == False
def any_neg(xs: List[int]) -> bool:
    return any(x < 0 for x in xs)
'''
    )
    assert all(r.status == VerificationStatus.BOUNDED_VERIFIED for r in all_any_rep)


def test_enumerate_and_nested_helper_function():
    enum_rep = verify_source(
        '''
from typing import List

# @ensures result >= 0
def indexed_sum(xs: List[int]) -> int:
    total = 0
    for i, x in enumerate(xs):
        total = total + i
    return total
'''
    )[0]
    assert enum_rep.status == VerificationStatus.BOUNDED_VERIFIED

    nested_ok = verify_source(
        '''
# @requires x >= 0
# @ensures result >= 0
def outer_double(x: int) -> int:
    def helper(v: int) -> int:
        return v * 2
    return helper(x)
'''
    )[0]
    assert nested_ok.status == VerificationStatus.VERIFIED

    closure_unsupported = verify_source(
        '''
# @requires x >= 0
# @ensures result >= 0
def outer_closure(x: int) -> int:
    offset = 1
    def helper(v: int) -> int:
        return v + offset
    return helper(x)
'''
    )[0]
    assert closure_unsupported.status == VerificationStatus.UNSUPPORTED


def test_dict_literal_ops_and_keyerror_detection():
    ok_rep = verify_source(
        '''
# @ensures result >= 0
def note_beats(note: str) -> int:
    table = {'o': 4, 'o|': 2, '.|': 1}
    if note in table:
        return table[note]
    return table.get(note, 0)
'''
    )[0]
    assert ok_rep.status == VerificationStatus.VERIFIED

    bug_rep = verify_source(
        '''
# @ensures result >= 0
def note_beats_unchecked(note: str) -> int:
    table = {'o': 4, 'o|': 2, '.|': 1}
    return table[note]
'''
    )[0]
    assert bug_rep.status == VerificationStatus.DISPROVEN
    assert "KeyError" in (bug_rep.counterexamples[0].violated_contract or "")

    mutate_rep = verify_source(
        '''
# @ensures result == 2
def build_dict() -> int:
    d = {}
    d[1] = 10
    d[2] = 20
    return len(d)
'''
    )[0]
    assert mutate_rep.status == VerificationStatus.VERIFIED


def test_examples_all_match_expected_outcomes():
    expected = {
        "double": VerificationStatus.VERIFIED,
        "double_combined": VerificationStatus.VERIFIED,
        "double_buggy": VerificationStatus.DISPROVEN,
        "shell_cd_depth": VerificationStatus.VERIFIED,
        "shell_cd_depth_buggy": VerificationStatus.DISPROVEN,
        "shell_ensure_root_path": VerificationStatus.VERIFIED,
        "shell_token_slice": VerificationStatus.VERIFIED,
        "git_blob_frame_size": VerificationStatus.VERIFIED,
        "git_blob_frame_size_buggy": VerificationStatus.DISPROVEN,
        "git_blob_extract_payload_len": VerificationStatus.VERIFIED,
        "git_frame_header": VerificationStatus.VERIFIED,
        "cache_insert_size": VerificationStatus.VERIFIED,
        "cache_insert_size_buggy": VerificationStatus.DISPROVEN,
        "cache_should_evict": VerificationStatus.VERIFIED,
        "cache_evict_one": VerificationStatus.VERIFIED,
        "queue_enqueue_size": VerificationStatus.VERIFIED,
        "queue_enqueue_size_buggy": VerificationStatus.DISPROVEN,
        "queue_dequeue_size": VerificationStatus.VERIFIED,
        "queue_ring_next": VerificationStatus.VERIFIED,
        "limiter_refill": VerificationStatus.VERIFIED,
        "limiter_refill_buggy": VerificationStatus.DISPROVEN,
        "limiter_consume": VerificationStatus.VERIFIED,
        "count_to_n_inductive": VerificationStatus.VERIFIED,
        "sum_bounded": VerificationStatus.BOUNDED_VERIFIED,
        "countdown_recursive": VerificationStatus.VERIFIED,
        "count_buggy_invariant": VerificationStatus.DISPROVEN,
    }
    from pathlib import Path

    examples_dir = Path(__file__).resolve().parent.parent / "examples"
    for py_file in sorted(examples_dir.glob("*.py")):
        for rep in verify_file(py_file):
            if rep.function_name in expected:
                assert rep.status == expected[rep.function_name], (
                    f"{rep.function_name}: expected {expected[rep.function_name]}, got {rep.status}\n{rep}"
                )
