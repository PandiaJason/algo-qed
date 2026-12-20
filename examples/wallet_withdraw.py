"""Real-world example: Manual tests vs buggy AI code vs ALGO(qed) proof.

Run directly:
    python examples/wallet_withdraw.py
    algo-qed verify examples/wallet_withdraw.py
"""

from algo_qed import ensures, requires, verify


@requires("balance >= 0")
@requires("amount >= 0")
@ensures("result >= 0")
def withdraw_buggy(balance: int, amount: int) -> int:
    """BUGGY: passes naive tests (amount <= balance), yet returns -1 for withdraw(0, 1)."""
    if amount <= balance:
        return balance - amount
    return balance - 1  # subtle bug: still subtracts 1 when amount > balance


@requires("balance >= 0")
@requires("amount >= 0")
@ensures("result >= 0")
@ensures("result == balance - amount if amount <= balance else result == balance")
def withdraw_fixed(balance: int, amount: int) -> int:
    """FIXED: proven for all balance >= 0 and amount >= 0."""
    if amount <= balance:
        return balance - amount
    return balance


if __name__ == "__main__":
    # 1. Happy-path unit tests pass on BOTH the buggy and fixed versions!
    assert withdraw_buggy(100, 30) == 70
    assert withdraw_buggy(50, 50) == 0
    assert withdraw_fixed(100, 30) == 70
    assert withdraw_fixed(50, 50) == 0
    print("Happy-path tests PASSED!")

    # 2. Manual check of the counterexample ALGO(qed) discovers:
    print("withdraw_buggy(0, 1) =", withdraw_buggy(0, 1))  # -1 (BUG!)
    print("withdraw_fixed(0, 1) =", withdraw_fixed(0, 1))  #  0 (OK!)
    print()

    # 3. Formal verification with ALGO(qed) / Z3:
    print(verify(withdraw_buggy))
    print()
    print(verify(withdraw_fixed))
