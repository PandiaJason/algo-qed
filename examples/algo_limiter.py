"""ALGO(limiter) formal verification examples.

Verifies token-bucket rate limiter capacity invariants, refill clamping,
and request admission state transitions.
"""

from algo_qed import ensures, requires


@requires("capacity > 0")
@requires("0 <= tokens <= capacity")
@requires("refill >= 0")
@ensures("0 <= result <= capacity")
@ensures("result >= tokens")
def limiter_refill(tokens: int, refill: int, capacity: int) -> int:
    """Refills tokens without exceeding bucket capacity."""
    updated = tokens + refill
    if updated > capacity:
        return capacity
    return updated


@requires("capacity > 0")
@requires("0 <= tokens <= capacity")
@requires("refill >= 0")
@ensures("0 <= result <= capacity")
def limiter_refill_buggy(tokens: int, refill: int, capacity: int) -> int:
    """BUGGY: does not clamp token count to bucket capacity."""
    return tokens + refill


@requires("capacity > 0")
@requires("0 <= tokens <= capacity")
@requires("cost > 0")
@ensures("0 <= result <= capacity")
@ensures("result == tokens - cost if tokens >= cost else result == tokens")
def limiter_consume(tokens: int, cost: int, capacity: int) -> int:
    """Consumes tokens if sufficient balance exists; otherwise rejects cleanly."""
    if tokens >= cost:
        return tokens - cost
    return tokens
