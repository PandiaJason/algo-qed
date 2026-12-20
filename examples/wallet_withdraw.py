"""Real-world example: Manual tests vs buggy AI code vs ALGO(qed) proof."""

from algo_qed import ensures, requires, verify


@requires("balance >= 0")
@requires("amount >= 0")
@ensures("result >= 0")
def withdraw_buggy(balance: int, amount: int) -> int:
    """BUGGY: passes naive tests where amount <= balance, but goes negative otherwise."""
    if amount <= balance:
        return balance - amount
    return balance - amount


@requires("balance >= 0")
@requires("amount >= 0")
@ensures("result >= 0")
@ensures("result == balance - amount if amount <= balance else result == balance")
def withdraw_fixed(balance: int, amount: int) -> int:
    """FIXED: mathematically proven for all non-negative balance and amount."""
    if amount <= balance:
        return balance - amount
    return balance


if __name__ == "__main__":
    # Both functions pass happy-path unit tests!
    assert withdraw_buggy(100, 30) == 70
    assert withdraw_buggy(50, 50) == 0
    assert withdraw_fixed(100, 30) == 70
    assert withdraw_fixed(50, 50) == 0
    print("Happy-path unit tests passed for BOTH functions.\n")

    print(verify(withdraw_buggy))
    print()
    print(verify(withdraw_fixed))
