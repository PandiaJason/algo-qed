"""ALGO(qed) flagship example: verified vs disproven double."""

from algo_qed import contract, ensures, requires, verify


@requires("x >= 0")
@ensures("result == x * 2")
def double(x: int) -> int:
    return x * 2


@contract(
    requires=["x >= 0"],
    ensures=["result == x * 2"],
)
def double_combined(x: int) -> int:
    return x + x


@requires("x >= 0")
@ensures("result == x * 2")
def double_buggy(x: int) -> int:
    return x * 3


if __name__ == "__main__":
    print(verify(double))
    print()
    print(verify(double_buggy))
