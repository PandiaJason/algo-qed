"""ALGO(queue) formal verification examples.

Verifies bounded FIFO queue size invariants, enqueue/dequeue correctness,
and underflow/overflow safety.
"""

from algo_qed import ensures, requires


@requires("capacity > 0")
@requires("0 <= size < capacity")
@ensures("result == size + 1")
@ensures("0 < result <= capacity")
def queue_enqueue_size(size: int, capacity: int) -> int:
    """Enqueuing into a non-full bounded queue increases size by 1."""
    return size + 1


@requires("capacity > 0")
@requires("0 <= size <= capacity")
@ensures("0 <= result <= capacity")
def queue_enqueue_size_buggy(size: int, capacity: int) -> int:
    """BUGGY: fails to guard against full queue overflow."""
    return size + 1


@requires("0 < size <= capacity")
@ensures("result == size - 1")
@ensures("0 <= result < capacity")
def queue_dequeue_size(size: int, capacity: int) -> int:
    """Dequeuing from a non-empty queue decreases size by 1."""
    return size - 1


@requires("capacity > 0")
@requires("0 <= head < capacity")
@ensures("0 <= result < capacity")
def queue_ring_next(head: int, capacity: int) -> int:
    """Ring-buffer index advance stays strictly within [0, capacity)."""
    return (head + 1) % capacity
