"""Safe, restricted contract expression parser.

Uses Python's `ast.parse(..., mode="eval")` and translates ONLY an explicit
allowlist of mathematical and specification AST nodes into ALGO(qed) IRExpr.
Never uses `eval()` or `exec()`.
"""

from __future__ import annotations

import ast
from typing import Any

from algo_qed.diagnostics.errors import InvalidContractError
from algo_qed.ir.expressions import (
    BinOp,
    BoolOp,
    Call,
    Compare,
    Const,
    DictLit,
    FieldAccess,
    IfExpr,
    Implies,
    Index,
    IRExpr,
    ListLit,
    MethodCall,
    Old,
    Quantifier,
    SetLit,
    Slice,
    TupleLit,
    UnaryOp,
    Var,
)
from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.types import (
    BOOL_TYPE,
    FLOAT_TYPE,
    INT_TYPE,
    NONE_TYPE,
    STR_TYPE,
    IRType,
)

# Forbidden dangerous identifiers/calls inside specifications
_FORBIDDEN_CALLS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "input",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "dir",
        "breakpoint",
        "exit",
        "quit",
        "system",
        "popen",
    }
)

# Allowed pure built-in/spec functions inside contracts
_ALLOWED_SPEC_FUNCS = frozenset(
    {
        "old",
        "forall",
        "exists",
        "implies",
        "len",
        "abs",
        "min",
        "max",
        "all",
        "any",
        "sum",
        "int",
        "bool",
        "float",
        "str",
        "sorted",
        "set",
        "list",
        "tuple",
        "range",
    }
)

_TYPE_NAME_MAP: dict[str, IRType] = {
    "int": INT_TYPE,
    "bool": BOOL_TYPE,
    "float": FLOAT_TYPE,
    "str": STR_TYPE,
}

_BINOP_MAP: dict[type[ast.operator], str] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.FloorDiv: "//",
    ast.Div: "/",
    ast.Mod: "%",
    ast.Pow: "**",
    ast.BitAnd: "&",
    ast.BitOr: "|",
    ast.BitXor: "^",
    ast.LShift: "<<",
    ast.RShift: ">>",
}

_UNARYOP_MAP: dict[type[ast.unaryop], str] = {
    ast.UAdd: "+",
    ast.USub: "-",
    ast.Not: "not",
    ast.Invert: "~",
}

_CMPOP_MAP: dict[type[ast.cmpop], str] = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.In: "in",
    ast.NotIn: "not in",
    ast.Is: "is",
    ast.IsNot: "is not",
}


class SafeContractParser:
    """Translates contract expression strings into restricted ALGO(qed) IRExpr nodes."""

    def __init__(self, allowed_functions: set[str] | None = None) -> None:
        self.allowed_functions = set(_ALLOWED_SPEC_FUNCS)
        if allowed_functions:
            self.allowed_functions.update(allowed_functions)

    def parse(self, source: str, location: SourceLocation | None = None) -> IRExpr:
        """Parse a contract expression string safely without executing code."""
        if not isinstance(source, str):
            raise InvalidContractError(
                f"Contract expression must be a string, got {type(source).__name__}",
                location,
            )
        stripped = source.strip()
        if not stripped:
            raise InvalidContractError("Contract expression cannot be empty", location)

        loc = location or SourceLocation()
        try:
            tree = ast.parse(stripped, mode="eval")
        except SyntaxError as exc:
            raise InvalidContractError(
                f"Malformed contract expression '{stripped}': {exc.msg}", loc
            ) from exc

        return self._translate(tree.body, loc, in_old=False)

    def _sub_loc(self, base: SourceLocation, node: ast.AST) -> SourceLocation:
        return SourceLocation(
            file=base.file,
            line=base.line,
            col=getattr(node, "col_offset", base.col),
        )

    def _translate(self, node: ast.expr, base_loc: SourceLocation, in_old: bool) -> IRExpr:
        loc = self._sub_loc(base_loc, node)

        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return Const(value=node.value, location=loc, ir_type=BOOL_TYPE)
            if isinstance(node.value, int):
                return Const(value=node.value, location=loc, ir_type=INT_TYPE)
            if isinstance(node.value, float):
                return Const(value=node.value, location=loc, ir_type=FLOAT_TYPE)
            if isinstance(node.value, str):
                return Const(value=node.value, location=loc, ir_type=STR_TYPE)
            if node.value is None:
                return Const(value=None, location=loc, ir_type=NONE_TYPE)
            raise InvalidContractError(
                f"Unsupported constant type {type(node.value).__name__} in contract", loc
            )

        if isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id.endswith("__"):
                raise InvalidContractError(
                    f"Dunder name '{node.id}' is forbidden in contracts", loc
                )
            return Var(name=node.id, location=loc)

        if isinstance(node, ast.UnaryOp):
            op = _UNARYOP_MAP.get(type(node.op))
            if op is None:
                raise InvalidContractError(
                    f"Unsupported unary operator {type(node.op).__name__}", loc
                )
            return UnaryOp(
                op=op,
                operand=self._translate(node.operand, base_loc, in_old),
                location=loc,
            )

        if isinstance(node, ast.BinOp):
            op = _BINOP_MAP.get(type(node.op))
            if op is None:
                raise InvalidContractError(
                    f"Unsupported binary operator {type(node.op).__name__}", loc
                )
            return BinOp(
                op=op,
                left=self._translate(node.left, base_loc, in_old),
                right=self._translate(node.right, base_loc, in_old),
                location=loc,
            )

        if isinstance(node, ast.BoolOp):
            op = "and" if isinstance(node.op, ast.And) else "or"
            return BoolOp(
                op=op,
                values=tuple(self._translate(v, base_loc, in_old) for v in node.values),
                location=loc,
            )

        if isinstance(node, ast.Compare):
            ops = []
            for c_op in node.ops:
                mapped = _CMPOP_MAP.get(type(c_op))
                if mapped is None:
                    raise InvalidContractError(
                        f"Unsupported comparison operator {type(c_op).__name__}", loc
                    )
                ops.append(mapped)
            return Compare(
                left=self._translate(node.left, base_loc, in_old),
                ops=tuple(ops),
                comparators=tuple(self._translate(c, base_loc, in_old) for c in node.comparators),
                location=loc,
                ir_type=BOOL_TYPE,
            )

        if isinstance(node, ast.IfExp):
            return IfExpr(
                condition=self._translate(node.test, base_loc, in_old),
                then_expr=self._translate(node.body, base_loc, in_old),
                else_expr=self._translate(node.orelse, base_loc, in_old),
                location=loc,
            )

        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                raise InvalidContractError(
                    f"Private/dunder attribute '{node.attr}' is forbidden in contracts", loc
                )
            return FieldAccess(
                target=self._translate(node.value, base_loc, in_old),
                field_name=node.attr,
                location=loc,
            )

        if isinstance(node, ast.Subscript):
            target = self._translate(node.value, base_loc, in_old)
            if isinstance(node.slice, ast.Slice):
                lower = (
                    self._translate(node.slice.lower, base_loc, in_old)
                    if node.slice.lower is not None
                    else None
                )
                upper = (
                    self._translate(node.slice.upper, base_loc, in_old)
                    if node.slice.upper is not None
                    else None
                )
                step = (
                    self._translate(node.slice.step, base_loc, in_old)
                    if node.slice.step is not None
                    else None
                )
                return Slice(target=target, lower=lower, upper=upper, step=step, location=loc)
            return Index(
                target=target,
                index=self._translate(node.slice, base_loc, in_old),
                location=loc,
            )

        if isinstance(node, ast.List):
            return ListLit(
                elements=tuple(self._translate(e, base_loc, in_old) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Tuple):
            return TupleLit(
                elements=tuple(self._translate(e, base_loc, in_old) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Set):
            return SetLit(
                elements=tuple(self._translate(e, base_loc, in_old) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Dict):
            keys: list[IRExpr] = []
            vals: list[IRExpr] = []
            for k, v in zip(node.keys, node.values):
                if k is None:
                    raise InvalidContractError("Dict unpacking is not allowed in contracts", loc)
                keys.append(self._translate(k, base_loc, in_old))
                vals.append(self._translate(v, base_loc, in_old))
            return DictLit(keys=tuple(keys), values=tuple(vals), location=loc)

        if isinstance(node, ast.Call):
            return self._translate_call(node, base_loc, in_old)

        if isinstance(node, ast.GeneratorExp):
            raise InvalidContractError(
                "Generator expressions are not yet supported in contracts; "
                "use forall(x, body) or exists(x, body)",
                loc,
            )

        raise InvalidContractError(
            f"Unsupported or disallowed construct '{type(node).__name__}' in contract", loc
        )

    def _translate_call(self, node: ast.Call, base_loc: SourceLocation, in_old: bool) -> IRExpr:
        loc = self._sub_loc(base_loc, node)

        # Method call inside contract (e.g., s.startswith("a"), d.get(k))
        if isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if attr in _FORBIDDEN_CALLS or attr.startswith("__"):
                raise InvalidContractError(
                    f"Method '{attr}' is forbidden in contracts", loc
                )
            if node.keywords:
                raise InvalidContractError(
                    f"Keyword arguments are not supported for contract method call '{attr}'", loc
                )
            return MethodCall(
                target=self._translate(node.func.value, base_loc, in_old),
                method_name=attr,
                args=tuple(self._translate(a, base_loc, in_old) for a in node.args),
                location=loc,
            )

        if not isinstance(node.func, ast.Name):
            raise InvalidContractError(
                "Only direct named function calls are allowed in contracts", loc
            )

        func_name = node.func.id
        if func_name in _FORBIDDEN_CALLS:
            raise InvalidContractError(
                f"Call to '{func_name}' is strictly forbidden in contracts", loc
            )

        if func_name == "old":
            if in_old:
                raise InvalidContractError("Nested old(old(...)) is not allowed", loc)
            if len(node.args) != 1 or node.keywords:
                raise InvalidContractError("old() requires exactly one positional argument", loc)
            return Old(
                expr=self._translate(node.args[0], base_loc, in_old=True),
                location=loc,
            )

        if func_name == "implies":
            if len(node.args) != 2 or node.keywords:
                raise InvalidContractError("implies() requires exactly two arguments", loc)
            return Implies(
                antecedent=self._translate(node.args[0], base_loc, in_old),
                consequent=self._translate(node.args[1], base_loc, in_old),
                location=loc,
                ir_type=BOOL_TYPE,
            )

        if func_name in ("forall", "exists"):
            return self._translate_quantifier(func_name, node, base_loc, in_old)

        if func_name not in self.allowed_functions:
            raise InvalidContractError(
                f"Function '{func_name}' is not allowed in contracts", loc
            )

        args = tuple(self._translate(a, base_loc, in_old) for a in node.args)
        kwargs = tuple(
            (kw.arg, self._translate(kw.value, base_loc, in_old))
            for kw in node.keywords
            if kw.arg is not None
        )
        return Call(func_name=func_name, args=args, kwargs=kwargs, location=loc)

    def _translate_quantifier(
        self, kind: str, node: ast.Call, base_loc: SourceLocation, in_old: bool
    ) -> Quantifier:
        loc = self._sub_loc(base_loc, node)
        if node.keywords:
            raise InvalidContractError(f"{kind}() does not accept keyword arguments", loc)

        if len(node.args) == 2:
            var_node, body_node = node.args
            var_type = INT_TYPE
        elif len(node.args) == 3:
            var_node, type_node, body_node = node.args
            if not isinstance(type_node, ast.Name) or type_node.id not in _TYPE_NAME_MAP:
                raise InvalidContractError(
                    f"Unsupported quantifier variable type in {kind}()", loc
                )
            var_type = _TYPE_NAME_MAP[type_node.id]
        else:
            raise InvalidContractError(
                f"{kind}() expects (var, body) or (var, type, body)", loc
            )

        if isinstance(var_node, ast.Name):
            vars_list = ((var_node.id, var_type),)
        elif isinstance(var_node, (ast.Tuple, ast.List)):
            vars_list_mut: list[tuple[str, IRType]] = []
            for elt in var_node.elts:
                if not isinstance(elt, ast.Name):
                    raise InvalidContractError(
                        f"Quantifier variable in {kind}() must be an identifier", loc
                    )
                vars_list_mut.append((elt.id, var_type))
            vars_list = tuple(vars_list_mut)
        else:
            raise InvalidContractError(
                f"Quantifier variable in {kind}() must be an identifier or tuple of identifiers",
                loc,
            )

        body = self._translate(body_node, base_loc, in_old)
        return Quantifier(
            kind=kind,
            variables=vars_list,
            body=body,
            location=loc,
            ir_type=BOOL_TYPE,
        )


def parse_contract_expr(
    source: str,
    location: SourceLocation | None = None,
    allowed_functions: set[str] | None = None,
) -> IRExpr:
    """Convenience helper to parse a single contract expression safely."""
    return SafeContractParser(allowed_functions=allowed_functions).parse(source, location)
