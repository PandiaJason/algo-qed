"""Adversarial soundness audit tests for ALGO(qed).

Deliberately tests subtle bugs, boundary overflows, broken invariants,
non-decreasing termination measures, vacuous contracts, and security isolation
to catch unsound VERIFIED results.
"""

from pathlib import Path

from algo_qed import VerificationStatus, verify_file, verify_source
from algo_qed.frontends.go import GoFrontend
from algo_qed.verification import Verifier


def _status(src: str, **kwargs) -> VerificationStatus:
    return verify_source(src, **kwargs)[0].status


def test_adversarial_subtle_off_by_one_and_sign_bugs():
    # Passes for small positive tests, fails at x == 0
    assert (
        _status(
            '''
@requires("x >= 0")
@ensures("result > 0")
def subtle_zero_bug(x: int) -> int:
    return x * x
'''
        )
        == VerificationStatus.DISPROVEN
    )

    # Passes for x < 1000, fails at huge x (tests cannot easily find this!)
    assert (
        _status(
            '''
@requires("x >= 0")
@ensures("result >= 0")
def hidden_large_input_bug(x: int) -> int:
    if x == 987654321012345:
        return -1
    return x
'''
        )
        == VerificationStatus.DISPROVEN
    )

    # Negative dividend floor-division trap: C-style assumption fails in Python
    assert (
        _status(
            '''
@requires("b > 0")
@ensures("result == -(abs(a) // b)")
def wrong_neg_div_assumption(a: int, b: int) -> int:
    return a // b
'''
        )
        == VerificationStatus.DISPROVEN
    )


def test_adversarial_loop_invariant_and_termination_bugs():
    # Invariant fails on entry (i starts at -1, violates 0 <= i)
    assert (
        _status(
            '''
@requires("n >= 0")
@ensures("result == n")
def bad_init_inv(n: int) -> int:
    i = -1
    while i < n:
        invariant("0 <= i <= n")
        decreases("n - i")
        i = i + 1
    return i
'''
        )
        == VerificationStatus.DISPROVEN
    )

    # Invariant holds on entry, NOT preserved across iteration
    assert (
        _status(
            '''
@requires("n >= 0")
@ensures("result == n")
def bad_preservation_inv(n: int) -> int:
    i = 0
    while i < n:
        invariant("0 <= i <= n")
        decreases("n - i")
        i = i + 3
    return i
'''
        )
        == VerificationStatus.DISPROVEN
    )

    # Invariant is preserved, but termination measure does NOT decrease
    assert (
        _status(
            '''
@requires("n >= 0")
@ensures("result >= 0")
def non_terminating_measure(n: int) -> int:
    i = 0
    while i < n:
        invariant("0 <= i <= n")
        decreases("n")
        i = i + 1
    return i
'''
        )
        == VerificationStatus.DISPROVEN
    )

    # Recursive function with non-decreasing measure must be DISPROVEN
    assert (
        _status(
            '''
@requires("n >= 0")
@ensures("result >= 0")
@decreases("n")
def bad_recursive_decreases(n: int) -> int:
    if n == 0:
        return 0
    return bad_recursive_decreases(n + 1)
'''
        )
        == VerificationStatus.DISPROVEN
    )


def test_adversarial_go_signed_int32_underflow_and_mul_overflow():
    go_src = '''
package audit

// @requires a <= 0
// @ensures result <= 0
func SubUnderflowBug(a int32, b int32) int32 {
	return a - b
}

// @requires a >= 0
// @ensures result >= 0
func MulOverflowBug(a int32, b int32) int32 {
	return a * b
}
'''
    mod = GoFrontend().parse_source(go_src)
    verifier = Verifier(confirm_counterexamples=False)
    by_name = {fn.name: verifier.verify_function(fn) for fn in mod.functions}

    assert by_name["SubUnderflowBug"].status == VerificationStatus.DISPROVEN
    assert by_name["MulOverflowBug"].status == VerificationStatus.DISPROVEN


def test_security_isolation_never_executes_untrusted_module_code(tmp_path: Path):
    marker = tmp_path / "pwned.txt"
    evil = tmp_path / "evil.py"
    evil.write_text(
        f'''
from pathlib import Path
Path({str(marker)!r}).write_text("EXECUTED")

@requires("x >= 0")
@ensures("result == x * 2")
def innocent_looking(x: int) -> int:
    return x * 2
''',
        encoding="utf-8",
    )
    reports = verify_file(evil, confirm_counterexamples=False)
    assert len(reports) == 1
    assert reports[0].status == VerificationStatus.VERIFIED
    # Crucial security invariant: untrusted top-level code MUST NEVER have run!
    assert not marker.exists()


def test_unconstrained_vacuous_or_unsound_assert_caught():
    # Contradictory precondition must NEVER produce VERIFIED
    assert (
        _status(
            '''
@requires("x == 1")
@requires("x == 2")
@ensures("result == 0")
def impossible_pre(x: int) -> int:
    return 42
'''
        )
        == VerificationStatus.INVALID_CONTRACT
    )

    # False qed_assert inside body must be DISPROVEN
    assert (
        _status(
            '''
@requires("x >= 0")
@ensures("result >= 0")
def bad_qed_assert(x: int) -> int:
    y = x - 1
    qed_assert("y >= 0")
    return x
'''
        )
        == VerificationStatus.DISPROVEN
    )


def test_adversarial_go_unsigned_uint32_soundness():
    go_src = '''
package uintaudit

// @requires a <= 1000
// @requires b <= 1000
// @ensures result >= a
func UAddSafe(a uint32, b uint32) uint32 {
	return a + b
}

// @ensures result >= a
func UAddOverflowBug(a uint32, b uint32) uint32 {
	return a + b
}

// @ensures result <= a
func USubUnderflowBug(a uint32, b uint32) uint32 {
	return a - b
}

// @requires a >= b
// @ensures result <= a
func USubSafe(a uint32, b uint32) uint32 {
	return a - b
}

// @requires b > 0
// @ensures result <= a
func UDivSafe(a uint32, b uint32) uint32 {
	return a / b
}

// @requires a > 3000000000
// @ensures result == true
func UCompareHighBit(a uint32) bool {
	return a > 1000000000
}
'''
    mod = GoFrontend().parse_source(go_src)
    from algo_qed.symbolic import SymbolicLimits
    verifier = Verifier(confirm_counterexamples=False, limits=SymbolicLimits(overflow_mode="strict"))
    by_name = {fn.name: verifier.verify_function(fn) for fn in mod.functions}

    assert by_name["UAddSafe"].status == VerificationStatus.VERIFIED
    assert by_name["UAddOverflowBug"].status == VerificationStatus.DISPROVEN
    assert by_name["USubUnderflowBug"].status == VerificationStatus.DISPROVEN
    assert by_name["USubSafe"].status == VerificationStatus.VERIFIED
    assert by_name["UDivSafe"].status == VerificationStatus.VERIFIED
    # Must treat 3000000000 as > 1000000000 (unsigned!), NOT negative (signed!)
    assert by_name["UCompareHighBit"].status == VerificationStatus.VERIFIED


def test_adversarial_cpp_int32_min_overflow_traps():
    from algo_qed.api.public import verify_cpp_source

    cpp_src = '''
#include <cstdint>

// @requires b != 0
// @ensures result == a / b
int32_t div_min_neg1_bug(int32_t a, int32_t b) {
    return a / b;
}

// @requires b != 0
// @ensures result == a % b
int32_t mod_min_neg1_bug(int32_t a, int32_t b) {
    return a % b;
}

// @requires a != -2147483648
// @requires b != 0
// @ensures result == a / b
int32_t div_min_guarded_safe(int32_t a, int32_t b) {
    return a / b;
}

// @ensures result == -a
int32_t neg_min_bug(int32_t a) {
    return -a;
}

// @requires a != -2147483648
// @ensures result == -a
int32_t neg_min_guarded_safe(int32_t a) {
    return -a;
}
'''
    reports = {r.function_name: r for r in verify_cpp_source(cpp_src)}

    assert reports["div_min_neg1_bug"].status == VerificationStatus.DISPROVEN
    assert reports["div_min_neg1_bug"].counterexamples[0].inputs == {"a": -2147483648, "b": -1}
    assert reports["mod_min_neg1_bug"].status == VerificationStatus.DISPROVEN
    assert reports["mod_min_neg1_bug"].counterexamples[0].inputs == {"a": -2147483648, "b": -1}
    assert reports["div_min_guarded_safe"].status == VerificationStatus.VERIFIED
    assert reports["neg_min_bug"].status == VerificationStatus.DISPROVEN
    assert reports["neg_min_bug"].counterexamples[0].inputs == {"a": -2147483648}
    assert reports["neg_min_guarded_safe"].status == VerificationStatus.VERIFIED


def test_mutation_suite_catches_all_injected_bugs():
    mutations = [
        '''
@requires("lo <= hi")
@ensures("lo <= result <= hi")
def clamp_mut(x: int, lo: int, hi: int) -> int:
    if x < lo:
        return lo - 1
    if x > hi:
        return hi
    return x
''',
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def double_mut(x: int) -> int:
    return x * 2 + 1
''',
        '''
@requires("b >= 0")
@ensures("result >= 0")
def div_mut(a: int, b: int) -> int:
    if b >= 0:
        return a // b
    return 0
''',
        '''
@requires("len(s) >= 1")
@ensures("len(result) == 1")
def idx_mut(s: str) -> str:
    return s[len(s)]
''',
        '''
@requires("b > 0")
@ensures("0 <= result < b")
def mod_mut(a: int, b: int) -> int:
    return a % b - 1
''',
        '''
@modifies("self.a")
@ensures("result == 0")
def frame_mut(self) -> int:
    self.a = 1
    self.b = 2
    return 0
''',
        '''
@requires("n >= 0")
@ensures("result == n")
def loop_mut(n: int) -> int:
    i = 0
    while i < n:
        invariant("0 <= i <= n")
        decreases("n - i")
        i = i + 1
    return i + 1
''',
        '''
@requires("n >= 0")
@ensures("result == 0")
@decreases("n")
def rec_mut(n: int) -> int:
    if n == 0:
        return 1
    return rec_mut(n - 1)
''',
    ]
    for src in mutations:
        assert _status(src) == VerificationStatus.DISPROVEN


def test_unresolved_module_global_returns_unsupported_not_free_var():
    rep = verify_source(
        '''
# @requires x >= 0
# @ensures result >= 0
def uses_unknown_global(x: int) -> int:
    return x + MYSTERY_CONSTANT
'''
    )[0]
    assert rep.status == VerificationStatus.UNSUPPORTED


def test_ieee754_int_to_float64_coercion_does_not_crash():
    rep = verify_source(
        '''
# @requires 0 <= x <= 1
# @ensures result >= 0
def float_mixed(x: float) -> float:
    return x + 1
''',
        float_mode="ieee754",
    )[0]
    assert rep.status in (VerificationStatus.VERIFIED, VerificationStatus.DISPROVEN)


def test_astra_four_soundness_bugs_fixed():
    # Exact 4 repros reported against v0.1.4 — all must be DISPROVEN and confirmed by replay.
    repro_src = '''
# @requires x >= 2
# @ensures result == 1
def fallback(x: int) -> int:
    return x or 1

# @requires x >= 2
# @ensures result == 0
def missing(x: int) -> int:
    return

# @requires x >= 2
# @ensures result == 1
def select_value(x: int) -> int:
    return (x and 7) + 0

# @requires x >= 2
# @ensures result == 0
def update(x: int) -> int:
    a = [0]
    b = a
    b[0] = x
    return a[0]
'''
    reports = {r.function_name: r for r in verify_source(repro_src)}
    for name in ("fallback", "missing", "select_value", "update"):
        assert reports[name].status == VerificationStatus.DISPROVEN, f"{name} got {reports[name].status}"
        assert reports[name].counterexamples, f"{name} missing counterexample"
        assert reports[name].counterexamples[0].confirmed is True, f"{name} counterexample not confirmed"

    # Matching positive controls must prove VERIFIED.
    control_src = '''
# @requires x >= 2
# @ensures result == x
def fallback_ok(x: int) -> int:
    return x or 1

# @requires x >= 2
# @ensures result is None
def missing_ok(x: int):
    return

# @requires x >= 2
# @ensures result == 7
def select_value_ok(x: int) -> int:
    return (x and 7) + 0

# @requires x >= 2
# @ensures result == x
def update_ok(x: int) -> int:
    a = [0]
    b = a
    b[0] = x
    return a[0]

# @requires x >= 2
# @ensures result == 0
def rebind_no_alias_ok(x: int) -> int:
    a = [0]
    b = a
    b = [1]
    b[0] = x
    return a[0]

# @requires x >= 2
# @ensures result == x
def dict_alias_ok(x: int) -> int:
    d1 = {}
    d2 = d1
    d2[1] = x
    return d1[1]
'''
    ctrl_reports = {r.function_name: r for r in verify_source(control_src)}
    for name in ("fallback_ok", "missing_ok", "select_value_ok", "update_ok", "rebind_no_alias_ok", "dict_alias_ok"):
        assert ctrl_reports[name].status == VerificationStatus.VERIFIED, f"{name} got {ctrl_reports[name].status}"

    # Dict aliasing negative check
    dict_bug = verify_source(
        '''
# @requires x >= 2
# @ensures result == 0
def dict_alias_bug(x: int) -> int:
    d1 = {1: 0}
    d2 = d1
    d2[1] = x
    return d1[1]
'''
    )[0]
    assert dict_bug.status == VerificationStatus.DISPROVEN
    assert dict_bug.counterexamples[0].confirmed is True


def test_astra_aliasing_and_iadd_soundness_fixed():
    src = '''
# @requires x >= 2
# @ensures result == 0
def conditional(x: int) -> int:
    a = [0]
    b = a if x > 0 else [1]
    b[0] = x
    return a[0]

# @requires x >= 2
# @ensures result == 0
def via_or(x: int) -> int:
    a = [0]
    b = a or [1]
    b[0] = x
    return a[0]

# @requires x >= 2
# @ensures result == 1
def extend_list(x: int) -> int:
    a = [0]
    b = a
    b += [x]
    return len(a)

# @requires x >= 2
# @ensures result == 2
def extend_list_ok(x: int) -> int:
    a = [0]
    b = a
    b += [x]
    return len(a)
'''
    reports = {r.function_name: r for r in verify_source(src)}
    assert reports["conditional"].status == VerificationStatus.UNSUPPORTED
    assert reports["via_or"].status == VerificationStatus.UNSUPPORTED
    assert reports["extend_list"].status == VerificationStatus.DISPROVEN
    assert reports["extend_list"].counterexamples[0].confirmed is True
    assert reports["extend_list_ok"].status == VerificationStatus.VERIFIED


def test_astra_reverse_aliasing_soundness_fixed():
    src = '''
# @requires x >= 2
# @ensures result == 0
def reverse_conditional(x: int) -> int:
    a = [0]
    b = a if x > 0 else [1]
    a[0] = x
    return b[0]

# @requires x >= 2
# @ensures result == 1
def reverse_append(x: int) -> int:
    a = [0]
    b = a or [1]
    a.append(x)
    return len(b)

# @requires x >= 2
# @ensures result == 1
def reverse_extend(x: int) -> int:
    a = [0]
    b = a if x > 0 else [1]
    a += [x]
    return len(b)

# @requires x >= 2
# @ensures result == 0
def transitive_reverse_alias(x: int) -> int:
    a = [0]
    b = a
    c = b if x > 0 else [1]
    a[0] = x
    return c[0]
'''
    reports = {r.function_name: r for r in verify_source(src)}
    for name in ("reverse_conditional", "reverse_append", "reverse_extend", "transitive_reverse_alias"):
        assert reports[name].status == VerificationStatus.UNSUPPORTED, f"{name} got {reports[name].status}"


def test_astra_param_nested_and_self_rebind_aliasing_fixed():
    src = '''
# @requires len(a) == 1
# @requires len(b) == 1
# @ensures result == 1
def shared(a: list[int], b: list[int]) -> int:
    a.append(2)
    return len(b)

# @requires x >= 2
# @ensures result == 0
def nested(x: int) -> int:
    a = [0]
    box = [a]
    a[0] = x
    return box[0][0]

# @requires x >= 2
# @ensures result == 0
def rebind(x: int) -> int:
    a = [0]
    b = a
    a = a or [1]
    b[0] = x
    return a[0]
'''
    reports = {r.function_name: r for r in verify_source(src)}
    for name in ("shared", "nested", "rebind"):
        assert reports[name].status == VerificationStatus.UNSUPPORTED, f"{name} got {reports[name].status}"


def test_astra_nested_container_operations_unsupported():
    src = '''
# @requires x >= 2
# @ensures result == 0
def append_nested(x: int) -> int:
    a = [0]
    box = [[1]]
    box.append(a)
    a[0] = x
    return box[1][0]

# @requires x >= 2
# @ensures result == 0
def store_nested(x: int) -> int:
    a = [0]
    box = [[1]]
    box[0] = a
    a[0] = x
    return box[0][0]

# @requires x >= 2
# @ensures result == 0
def concat_nested(x: int) -> int:
    a = [0]
    box = [[1]] + [a]
    a[0] = x
    return box[1][0]

# @requires x >= 2
# @ensures result == 0
def extend_nested(x: int) -> int:
    a = [0]
    box = [[1]]
    box += [a]
    a[0] = x
    return box[1][0]
'''
    reports = {r.function_name: r for r in verify_source(src)}
    for name in ("append_nested", "store_nested", "concat_nested", "extend_nested"):
        assert reports[name].status == VerificationStatus.UNSUPPORTED, f"{name} got {reports[name].status}"


def test_astra_expr_effects_dict_keys_and_call_mutation_fixed():
    src = '''
# @requires x >= 2
# @ensures result == 1
def append_expr(x: int) -> int:
    a = [0]
    ignored = a.append(x)
    return len(a)

# @requires x >= 2
# @ensures result == True
def lookup(x: int) -> bool:
    d = {1: 7}
    return d.get(x) == 0

# @requires x >= 2
# @ensures result == 0
def bool_key(x: int) -> int:
    d = {1: x}
    return d.get(True, 0)

# @ensures result == 1
def grow(a: list[int]) -> int:
    a.append(2)
    return 1

# @requires x >= 2
# @ensures result == 1
def caller(x: int) -> int:
    a = [x]
    ignored = grow(a)
    return len(a)
'''
    reports = {r.function_name: r for r in verify_source(src)}
    assert reports["append_expr"].status == VerificationStatus.UNSUPPORTED
    assert reports["lookup"].status == VerificationStatus.UNSUPPORTED
    assert reports["bool_key"].status == VerificationStatus.DISPROVEN
    assert reports["bool_key"].counterexamples[0].confirmed is True
    assert reports["caller"].status == VerificationStatus.UNSUPPORTED
