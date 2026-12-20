"""Universal typed IR type system.

Preserves language-specific distinctions (e.g., Python arbitrary-precision Int
vs Go/C++ fixed-width signed/unsigned integers).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class IRType:
    """Base class for all IR types."""

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.__class__.__name__}

    def __str__(self) -> str:
        return self.__class__.__name__.removesuffix("Type").lower()


@dataclass(frozen=True)
class IntType(IRType):
    """Arbitrary-precision integer (default for Python int)."""

    bit_width: int | None = None  # None = arbitrary precision
    signed: bool = True

    def __str__(self) -> str:
        if self.bit_width is None:
            return "int"
        prefix = "i" if self.signed else "u"
        return f"{prefix}{self.bit_width}"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "IntType", "bit_width": self.bit_width, "signed": self.signed}


@dataclass(frozen=True)
class BoolType(IRType):
    """Boolean type."""

    def __str__(self) -> str:
        return "bool"


@dataclass(frozen=True)
class FloatType(IRType):
    """Floating-point type (Real or IEEE 754 mode)."""

    bit_width: int = 64

    def __str__(self) -> str:
        return f"float{self.bit_width}" if self.bit_width != 64 else "float"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "FloatType", "bit_width": self.bit_width}


@dataclass(frozen=True)
class StrType(IRType):
    """Unicode string type."""

    def __str__(self) -> str:
        return "str"


@dataclass(frozen=True)
class NoneType(IRType):
    """Unit / None type."""

    def __str__(self) -> str:
        return "None"


@dataclass(frozen=True)
class ListType(IRType):
    """Mutable ordered sequence type."""

    element: IRType

    def __str__(self) -> str:
        return f"list[{self.element}]"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "ListType", "element": self.element.to_dict()}


@dataclass(frozen=True)
class TupleType(IRType):
    """Immutable ordered sequence type."""

    elements: tuple[IRType, ...] = ()

    def __str__(self) -> str:
        if not self.elements:
            return "tuple"
        return f"tuple[{', '.join(str(e) for e in self.elements)}]"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "TupleType", "elements": [e.to_dict() for e in self.elements]}


@dataclass(frozen=True)
class DictType(IRType):
    """Mapping type."""

    key: IRType
    value: IRType

    def __str__(self) -> str:
        return f"dict[{self.key}, {self.value}]"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "DictType", "key": self.key.to_dict(), "value": self.value.to_dict()}


@dataclass(frozen=True)
class SetType(IRType):
    """Unordered unique collection type."""

    element: IRType

    def __str__(self) -> str:
        return f"set[{self.element}]"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "SetType", "element": self.element.to_dict()}


@dataclass(frozen=True)
class ObjectType(IRType):
    """Nominal class / struct type."""

    name: str

    def __str__(self) -> str:
        return self.name

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "ObjectType", "name": self.name}


@dataclass(frozen=True)
class OptionalType(IRType):
    """Nullable / Optional type."""

    inner: IRType

    def __str__(self) -> str:
        return f"Optional[{self.inner}]"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "OptionalType", "inner": self.inner.to_dict()}


@dataclass(frozen=True)
class UnknownType(IRType):
    """Explicitly unknown/dynamic type."""

    def __str__(self) -> str:
        return "Any"


INT_TYPE = IntType()
BOOL_TYPE = BoolType()
FLOAT_TYPE = FloatType()
STR_TYPE = StrType()
NONE_TYPE = NoneType()
UNKNOWN_TYPE = UnknownType()
