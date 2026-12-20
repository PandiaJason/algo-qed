"""Python type annotation translator to ALGO(qed) IR types."""

from __future__ import annotations

import ast

from algo_qed.ir.types import (
    BOOL_TYPE,
    FLOAT_TYPE,
    INT_TYPE,
    NONE_TYPE,
    STR_TYPE,
    UNKNOWN_TYPE,
    DictType,
    IRType,
    ListType,
    ObjectType,
    OptionalType,
    SetType,
    TupleType,
)

_SIMPLE_TYPES: dict[str, IRType] = {
    "int": INT_TYPE,
    "bool": BOOL_TYPE,
    "float": FLOAT_TYPE,
    "str": STR_TYPE,
    "None": NONE_TYPE,
    "Any": UNKNOWN_TYPE,
}


def translate_annotation(node: ast.expr | None) -> IRType:
    """Translate a Python AST type annotation into an IRType."""
    if node is None:
        return UNKNOWN_TYPE

    if isinstance(node, ast.Constant):
        if node.value is None:
            return NONE_TYPE
        if isinstance(node.value, str):
            try:
                parsed = ast.parse(node.value, mode="eval").body
                return translate_annotation(parsed)
            except SyntaxError:
                return ObjectType(name=node.value)

    if isinstance(node, ast.Name):
        if node.id in _SIMPLE_TYPES:
            return _SIMPLE_TYPES[node.id]
        if node.id in ("list", "List"):
            return ListType(UNKNOWN_TYPE)
        if node.id in ("tuple", "Tuple"):
            return TupleType()
        if node.id in ("dict", "Dict"):
            return DictType(UNKNOWN_TYPE, UNKNOWN_TYPE)
        if node.id in ("set", "Set"):
            return SetType(UNKNOWN_TYPE)
        return ObjectType(name=node.id)

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = translate_annotation(node.left)
        right = translate_annotation(node.right)
        if right == NONE_TYPE:
            return OptionalType(left)
        if left == NONE_TYPE:
            return OptionalType(right)
        return UNKNOWN_TYPE

    if isinstance(node, ast.Subscript):
        base_name = None
        if isinstance(node.value, ast.Name):
            base_name = node.value.id
        elif isinstance(node.value, ast.Attribute):
            base_name = node.value.attr

        slice_node = node.slice
        if base_name in ("list", "List", "Sequence"):
            return ListType(translate_annotation(slice_node))
        if base_name in ("set", "Set", "frozenset", "FrozenSet"):
            return SetType(translate_annotation(slice_node))
        if base_name in ("tuple", "Tuple"):
            if isinstance(slice_node, ast.Tuple):
                elts = tuple(translate_annotation(e) for e in slice_node.elts)
                return TupleType(elts)
            return TupleType((translate_annotation(slice_node),))
        if base_name in ("dict", "Dict", "Mapping"):
            if isinstance(slice_node, ast.Tuple) and len(slice_node.elts) == 2:
                return DictType(
                    translate_annotation(slice_node.elts[0]),
                    translate_annotation(slice_node.elts[1]),
                )
            return DictType(UNKNOWN_TYPE, UNKNOWN_TYPE)
        if base_name == "Optional":
            return OptionalType(translate_annotation(slice_node))

    return UNKNOWN_TYPE
