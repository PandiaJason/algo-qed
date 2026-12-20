"""Static AST-based contract extraction.

Extracts ALGO(qed) decorators (@requires, @ensures, @invariant, @decreases,
@modifies, @raises, @contract) directly from Python AST without importing or
executing untrusted source code.
"""

from __future__ import annotations

import ast

from algo_qed.contracts.ast import ContractClause, ContractSpec
from algo_qed.contracts.parser import SafeContractParser
from algo_qed.diagnostics.errors import InvalidContractError
from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.statements import FunctionContractIR


def _decorator_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _extract_string_literal(node: ast.expr, loc: SourceLocation, kind: str) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    raise InvalidContractError(
        f"@{kind} expects string literal argument(s) for static verification", loc
    )


def _extract_string_seq(node: ast.expr, loc: SourceLocation, kind: str) -> list[str]:
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_extract_string_literal(elt, loc, kind) for elt in node.elts]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    raise InvalidContractError(
        f"@{kind} in @contract expects a sequence of string literals", loc
    )


def extract_contract_spec(
    decorators: list[ast.expr],
    file_path: str = "<string>",
) -> ContractSpec:
    """Extract a ContractSpec statically from a list of AST decorator nodes."""
    spec = ContractSpec()

    for dec in decorators:
        if not isinstance(dec, ast.Call):
            continue
        name = _decorator_name(dec.func)
        if name is None:
            continue

        loc = SourceLocation(
            file=file_path,
            line=getattr(dec, "lineno", 1),
            col=getattr(dec, "col_offset", 0),
        )

        if name in ("requires", "ensures", "invariant", "decreases"):
            if len(dec.args) != 1 or dec.keywords:
                raise InvalidContractError(
                    f"@{name} requires exactly one string expression argument", loc
                )
            raw = _extract_string_literal(dec.args[0], loc, name)
            clause = ContractClause(kind=name, raw=raw, location=loc)
            if name == "requires":
                spec.requires.append(clause)
            elif name == "ensures":
                spec.ensures.append(clause)
            elif name == "invariant":
                spec.invariants.append(clause)
            else:
                spec.decreases.append(clause)

        elif name == "modifies":
            for arg in dec.args:
                spec.modifies.append(_extract_string_literal(arg, loc, "modifies"))

        elif name == "raises":
            for arg in dec.args:
                spec.raises.append(_extract_string_literal(arg, loc, "raises"))

        elif name == "contract":
            for kw in dec.keywords:
                if kw.arg is None:
                    raise InvalidContractError(
                        "**kwargs unpacking is not allowed in @contract", loc
                    )
                if kw.arg in ("requires", "ensures", "invariants", "decreases"):
                    kind = "invariant" if kw.arg == "invariants" else kw.arg
                    for raw in _extract_string_seq(kw.value, loc, kw.arg):
                        clause = ContractClause(kind=kind, raw=raw, location=loc)
                        if kind == "requires":
                            spec.requires.append(clause)
                        elif kind == "ensures":
                            spec.ensures.append(clause)
                        elif kind == "invariant":
                            spec.invariants.append(clause)
                        else:
                            spec.decreases.append(clause)
                elif kw.arg == "modifies":
                    spec.modifies.extend(_extract_string_seq(kw.value, loc, "modifies"))
                elif kw.arg == "raises":
                    spec.raises.extend(_extract_string_seq(kw.value, loc, "raises"))
                else:
                    raise InvalidContractError(
                        f"Unknown @contract keyword argument '{kw.arg}'", loc
                    )

    return spec


def compile_contract_spec(
    spec: ContractSpec,
    allowed_functions: set[str] | None = None,
) -> FunctionContractIR:
    """Safely parse all clauses in a ContractSpec into a FunctionContractIR."""
    parser = SafeContractParser(allowed_functions=allowed_functions)

    req_ir = tuple(
        (c.raw, parser.parse(c.raw, c.location), c.location) for c in spec.requires
    )
    ens_ir = tuple(
        (c.raw, parser.parse(c.raw, c.location), c.location) for c in spec.ensures
    )
    inv_ir = tuple(
        (c.raw, parser.parse(c.raw, c.location), c.location) for c in spec.invariants
    )
    dec_ir = tuple(
        (c.raw, parser.parse(c.raw, c.location), c.location) for c in spec.decreases
    )

    return FunctionContractIR(
        requires=req_ir,
        ensures=ens_ir,
        invariants=inv_ir,
        decreases=dec_ir,
        modifies=tuple(spec.modifies),
        raises=tuple(spec.raises),
    )
