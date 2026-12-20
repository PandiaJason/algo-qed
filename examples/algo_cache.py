"""ALGO(cache) formal verification examples.

Verifies cache capacity invariants, eviction triggers, and size transitions
for both correct and intentionally incorrect implementations.
"""

from algo_qed import ensures, invariant, requires


@requires("capacity > 0")
@requires("0 <= size <= capacity")
@ensures("0 <= result <= capacity")
@ensures("result == size + 1 if size < capacity else result == capacity")
def cache_insert_size(size: int, capacity: int) -> int:
    """Inserting into a bounded LRU cache increments size or evicts one item."""
    if size < capacity:
        return size + 1
    # Evict LRU item and insert new item -> size stays at capacity
    return size


@requires("capacity > 0")
@requires("0 <= size <= capacity")
@ensures("0 <= result <= capacity")
def cache_insert_size_buggy(size: int, capacity: int) -> int:
    """BUGGY: inserts without evicting when cache is already at capacity."""
    return size + 1


@requires("capacity > 0")
@requires("0 <= size <= capacity")
@requires("hit == False or hit == True")
@ensures("result == (size == capacity and not hit)")
def cache_should_evict(size: int, capacity: int, hit: bool) -> bool:
    """Eviction occurs iff the cache is full and the access is a miss."""
    return (size == capacity) and (not hit)


@requires("capacity > 0")
@requires("0 <= size <= capacity")
@ensures("0 <= result <= capacity")
@ensures("result <= size")
def cache_evict_one(size: int, capacity: int) -> int:
    """Safely evicts at most one entry without going negative."""
    if size > 0:
        return size - 1
    return 0
