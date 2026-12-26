"""Exact Python semantic helpers for SMT translation.

Python's integer division (//) and modulo (%) differ from C/SMT-LIB truncating
division/remainder when operands are negative:
  - Python floors toward -infinity:  -7 // 3 == -3,  -7 % 3 == 2
  - Python modulo keeps the divisor's sign: 7 % -3 == -2,  7 // -3 == -3
"""

from __future__ import annotations

from typing import Any

import z3

PY_NONE_SORT = z3.DeclareSort("__PyNone")
PY_NONE_VAL = z3.Const("__py_none", PY_NONE_SORT)


def is_py_none(expr: Any) -> bool:
    """True iff `expr` is the singleton Python None Z3 sentinel."""
    return z3.is_expr(expr) and expr.sort() == PY_NONE_SORT


def py_floor_div(a: z3.ArithRef, b: z3.ArithRef) -> z3.ArithRef:
    """Exact arbitrary-precision Python floor division `a // b` (for b != 0).

    Z3's integer `/` is Euclidean division (remainder always >= 0):
      a = q_e * b + r_e,  0 <= r_e < |b|
    When b > 0, Euclidean division equals Python floor division.
    When b < 0, if r_e == 0 they agree; otherwise floor division is q_e - 1.
    """
    q_e = a / b
    r_e = a % b
    return z3.If(
        b > 0,
        q_e,
        z3.If(r_e == 0, q_e, q_e - 1),
    )


def py_mod(a: z3.ArithRef, b: z3.ArithRef) -> z3.ArithRef:
    """Exact arbitrary-precision Python modulo `a % b` (for b != 0).

    Always satisfies: a == py_floor_div(a, b) * b + py_mod(a, b)
    and the result has the same sign as b (or is 0).
    """
    r_e = a % b
    return z3.If(
        b > 0,
        r_e,
        z3.If(r_e == 0, z3.IntVal(0), r_e + b),
    )


def py_abs(x: z3.ArithRef) -> z3.ArithRef:
    """Exact abs(x)."""
    return z3.If(x >= 0, x, -x)


def py_min(values: list[z3.ArithRef]) -> z3.ArithRef:
    """Exact min(...) over a non-empty list of numeric expressions."""
    res = values[0]
    for v in values[1:]:
        res = z3.If(v < res, v, res)
    return res


def py_max(values: list[z3.ArithRef]) -> z3.ArithRef:
    """Exact max(...) over a non-empty list of numeric expressions."""
    res = values[0]
    for v in values[1:]:
        res = z3.If(v > res, v, res)
    return res


def py_normalize_index(idx: z3.ArithRef, length: z3.ArithRef) -> z3.ArithRef:
    """Normalize a Python sequence index (handles negative indexing)."""
    return z3.If(idx < 0, length + idx, idx)


def py_index_in_bounds(idx: z3.ArithRef, length: z3.ArithRef) -> z3.BoolRef:
    """True iff `idx` is a valid index for a Python sequence of length `length`."""
    return z3.And(idx >= -length, idx < length)


def py_to_bool(expr: Any) -> z3.BoolRef:
    """Convert a Z3 expression to a Python truthiness Z3 BoolRef."""
    if is_py_none(expr):
        return z3.BoolVal(False)
    if z3.is_bool(expr):
        return expr
    if z3.is_int(expr):
        return expr != 0
    if z3.is_real(expr):
        return expr != 0
    if z3.is_string(expr):
        return z3.Length(expr) > 0
    if z3.is_seq(expr):
        return z3.Length(expr) > 0
    raise TypeError(f"Cannot convert Z3 sort {expr.sort()} to boolean truthiness")


def py_bool_to_int(expr: z3.BoolRef) -> z3.ArithRef:
    """Python bool is a subclass of int: True == 1, False == 0."""
    return z3.If(expr, z3.IntVal(1), z3.IntVal(0))


def py_pow_const(base: z3.ArithRef, exp: int) -> z3.ArithRef:
    """Exact integer exponentiation for non-negative constant exponents."""
    if exp < 0:
        raise ValueError("Negative constant integer exponent produces float")
    if exp == 0:
        return z3.IntVal(1)
    result: z3.ArithRef = z3.IntVal(1)
    cur = base
    n = exp
    while n > 0:
        if n & 1:
            result = result * cur
        n >>= 1
        if n > 0:
            cur = cur * cur
    return result
