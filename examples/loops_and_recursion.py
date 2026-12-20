"""Loop invariants, termination proofs, and recursion verification examples."""

from algo_qed import decreases, ensures, invariant, qed_assert, requires


@requires("n >= 0")
@ensures("result == n")
def count_to_n_inductive(n: int) -> int:
    """Inductively proven loop with explicit invariant and termination measure."""
    i = 0
    while i < n:
        invariant("0 <= i <= n")
        decreases("n - i")
        i = i + 1
    qed_assert("i == n")
    return i


@requires("n >= 0")
@ensures("result >= 0")
def sum_bounded(n: int) -> int:
    """Loop without invariant: explicitly reported as BOUNDED_VERIFIED."""
    total = 0
    i = 0
    while i < n:
        total = total + i
        i = i + 1
    return total


@requires("n >= 0")
@ensures("result >= 0")
@decreases("n")
def countdown_recursive(n: int) -> int:
    """Recursive function with verified @decreases termination measure."""
    if n == 0:
        return 0
    return countdown_recursive(n - 1)


@requires("n >= 0")
@ensures("result == n")
def count_buggy_invariant(n: int) -> int:
    """BUGGY: violates invariant i <= n by incrementing by 2."""
    i = 0
    while i < n:
        invariant("0 <= i <= n")
        decreases("n - i")
        i = i + 2
    return i
