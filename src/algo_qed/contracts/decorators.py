"""Public contract decorators and specification markers for Python functions."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from algo_qed.contracts.ast import ContractClause, ContractSpec

F = TypeVar("F", bound=Callable[..., Any])

CONTRACT_ATTR = "__algo_qed_contract__"


def _get_or_create_contract(obj: Any) -> ContractSpec:
    spec = getattr(obj, CONTRACT_ATTR, None)
    if spec is None:
        spec = ContractSpec()
        setattr(obj, CONTRACT_ATTR, spec)
    return spec


def requires(expr: str) -> Callable[[F], F]:
    """Declare a precondition that callers must satisfy."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        spec.requires.append(ContractClause(kind="requires", raw=expr))
        return obj

    return decorator


def ensures(expr: str) -> Callable[[F], F]:
    """Declare a postcondition that the implementation must satisfy."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        spec.ensures.append(ContractClause(kind="ensures", raw=expr))
        return obj

    return decorator


def invariant(expr: str) -> Callable[[F], F]:
    """Declare a class or loop boundary invariant."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        spec.invariants.append(ContractClause(kind="invariant", raw=expr))
        return obj

    return decorator


def decreases(expr: str) -> Callable[[F], F]:
    """Declare a well-founded termination measure."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        spec.decreases.append(ContractClause(kind="decreases", raw=expr))
        return obj

    return decorator


def modifies(*targets: str) -> Callable[[F], F]:
    """Declare state/fields that a function is permitted to mutate."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        spec.modifies.extend(targets)
        return obj

    return decorator


def raises(*exc_names: str) -> Callable[[F], F]:
    """Declare exceptions a function is permitted to raise."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        spec.raises.extend(exc_names)
        return obj

    return decorator


def contract(
    *,
    requires: Sequence[str] = (),
    ensures: Sequence[str] = (),
    invariants: Sequence[str] = (),
    decreases: Sequence[str] = (),
    modifies: Sequence[str] = (),
    raises: Sequence[str] = (),
) -> Callable[[F], F]:
    """Combined contract decorator specifying pre/postconditions and metadata."""

    def decorator(obj: F) -> F:
        spec = _get_or_create_contract(obj)
        for expr in requires:
            spec.requires.append(ContractClause(kind="requires", raw=expr))
        for expr in ensures:
            spec.ensures.append(ContractClause(kind="ensures", raw=expr))
        for expr in invariants:
            spec.invariants.append(ContractClause(kind="invariant", raw=expr))
        for expr in decreases:
            spec.decreases.append(ContractClause(kind="decreases", raw=expr))
        spec.modifies.extend(modifies)
        spec.raises.extend(raises)
        return obj

    return decorator


def qed_assert(condition: str | bool, message: str | None = None) -> None:
    """Explicit proof obligation marker recognized statically by ALGO(qed).

    At runtime, raises AssertionError only if a concrete bool False is passed.
    When given a string expression, acts as a no-op at runtime while creating a
    static proof obligation during formal verification.
    """
    if isinstance(condition, bool) and not condition:
        raise AssertionError(message or "qed_assert failed")


def old(value: Any) -> Any:
    """Specification-only pre-state marker (evaluated symbolically by ALGO(qed))."""
    return value


def forall(*args: Any) -> bool:
    """Specification-only universal quantifier marker."""
    return True


def exists(*args: Any) -> bool:
    """Specification-only existential quantifier marker."""
    return True


def implies(antecedent: bool, consequent: bool) -> bool:
    """Logical implication: (not antecedent) or consequent."""
    return (not antecedent) or consequent


def get_contract(obj: Any) -> ContractSpec | None:
    """Retrieve the ContractSpec attached to a decorated Python callable/class."""
    return getattr(obj, CONTRACT_ATTR, None)
