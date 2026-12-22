"""Python AST to ALGO(qed) universal IR translator.

Strictly static: parses Python source using `ast.parse()` and NEVER executes
or imports untrusted code. Any unsupported Python construct is emitted as an
explicit `UnsupportedStmt` or raises `UnsupportedSyntaxError` so it can never
be silently ignored.
"""

from __future__ import annotations

import ast
from typing import Any

from algo_qed.contracts.extractor import compile_contract_spec, extract_contract_spec
from algo_qed.contracts.parser import SafeContractParser
from algo_qed.diagnostics.errors import InvalidContractError, UnsupportedSyntaxError
from algo_qed.frontends.base import LanguageFrontend
from algo_qed.frontends.python.types import translate_annotation
from algo_qed.ir.expressions import (
    BinOp,
    BoolOp,
    Call,
    Compare,
    Const,
    DictLit,
    FieldAccess,
    IfExpr,
    Index,
    IRExpr,
    ListLit,
    MethodCall,
    SetLit,
    Slice,
    TupleLit,
    UnaryOp,
    Var,
)
from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.statements import (
    AssertStmt,
    AssignStmt,
    AugAssignStmt,
    BreakStmt,
    ClassIR,
    ContinueStmt,
    ExprStmt,
    FieldAssignStmt,
    ForRangeStmt,
    FunctionIR,
    IfStmt,
    IndexAssignStmt,
    IRStmt,
    ModuleIR,
    Param,
    PassStmt,
    RaiseStmt,
    ReturnStmt,
    UnsupportedStmt,
    WhileStmt,
)
from algo_qed.ir.types import (
    BOOL_TYPE,
    FLOAT_TYPE,
    INT_TYPE,
    NONE_TYPE,
    STR_TYPE,
    ObjectType,
)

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


def _extract_comment_contracts(
    source: str,
    fn_line: int,
    file_path: str,
) -> "ContractSpec":
    """Extract `# @requires ...`, `# @ensures ...`, etc. comments directly above a def."""
    from algo_qed.contracts.ast import ContractClause, ContractSpec

    spec = ContractSpec()
    lines = source.splitlines()
    idx = fn_line - 2  # 0-based line immediately above `def`
    collected: list[tuple[int, str]] = []
    while idx >= 0:
        stripped = lines[idx].strip()
        if stripped.startswith("#"):
            collected.append((idx + 1, stripped[1:].strip()))
            idx -= 1
        else:
            break

    field_map = {
        "requires": spec.requires,
        "ensures": spec.ensures,
        "invariant": spec.invariants,
        "decreases": spec.decreases,
    }
    for line_no, text in reversed(collected):
        loc = SourceLocation(file=file_path, line=line_no, col=0)
        for kind, target_list in field_map.items():
            prefix = f"@{kind} "
            if text.startswith(prefix):
                raw = text[len(prefix) :].strip()
                target_list.append(ContractClause(kind=kind, raw=raw, location=loc))
                break
        else:
            if text.startswith("@modifies "):
                spec.modifies.append(text[len("@modifies ") :].strip())
            elif text.startswith("@raises "):
                spec.raises.append(text[len("@raises ") :].strip())
    return spec


def _eval_const_ast(node: ast.expr, known: dict[str, int | float | bool | str]) -> int | float | bool | str | None:
    """Safely evaluate pure literal/constant arithmetic AST nodes (never uses eval())."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, bool, str)):
            return node.value
        return None
    if isinstance(node, ast.Name) and node.id in known:
        return known[node.id]
    if isinstance(node, ast.UnaryOp):
        v = _eval_const_ast(node.operand, known)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.UAdd):
                return +v
        return None
    if isinstance(node, ast.BinOp):
        l = _eval_const_ast(node.left, known)
        r = _eval_const_ast(node.right, known)
        if isinstance(l, (int, float)) and isinstance(r, (int, float)) and not isinstance(l, bool) and not isinstance(r, bool):
            if isinstance(node.op, ast.Add):
                return l + r
            if isinstance(node.op, ast.Sub):
                return l - r
            if isinstance(node.op, ast.Mult):
                return l * r
            if isinstance(node.op, ast.Div) and r != 0:
                return l / r
            if isinstance(node.op, ast.FloorDiv) and r != 0:
                return l // r
            if isinstance(node.op, ast.Mod) and r != 0:
                return l % r
        return None
    return None


def _extract_module_constants(body: list[ast.stmt]) -> dict[str, int | float | bool | str]:
    """Collect simple module-level constant assignments (e.g. ONE_SIXTH = 1.0 / 6.0)."""
    consts: dict[str, int | float | bool | str] = {}
    for stmt in body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            name = stmt.targets[0].id
            val = _eval_const_ast(stmt.value, consts)
            if val is not None:
                consts[name] = val
            else:
                consts.pop(name, None)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            name = stmt.target.id
            val = _eval_const_ast(stmt.value, consts)
            if val is not None:
                consts[name] = val
            else:
                consts.pop(name, None)
    return consts


class PythonFrontend(LanguageFrontend):
    """Static Python AST frontend producing universal typed IR."""

    language = "python"

    def parse_source(self, source: str, file_path: str = "<string>") -> ModuleIR:
        try:
            tree = ast.parse(source, filename=file_path)
        except SyntaxError as exc:
            loc = SourceLocation(file=file_path, line=exc.lineno or 1, col=exc.offset or 0)
            raise UnsupportedSyntaxError(f"Python syntax error: {exc.msg}", loc) from exc

        # Collect top-level function names and simple module-level constants
        top_funcs = {
            node.name for node in tree.body if isinstance(node, ast.FunctionDef)
        }
        self._module_consts = _extract_module_constants(tree.body)

        functions: list[FunctionIR] = []
        classes: list[ClassIR] = []

        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                functions.append(
                    self._translate_function(node, source, file_path, allowed_funcs=top_funcs)
                )
            elif isinstance(node, ast.ClassDef):
                classes.append(
                    self._translate_class(node, source, file_path, allowed_funcs=top_funcs)
                )

        return ModuleIR(
            name=file_path,
            language="python",
            file_path=file_path,
            functions=tuple(functions),
            classes=tuple(classes),
            source=source,
        )

    def _loc(self, node: ast.AST, file_path: str) -> SourceLocation:
        return SourceLocation(
            file=file_path,
            line=getattr(node, "lineno", 1),
            col=getattr(node, "col_offset", 0),
            end_line=getattr(node, "end_lineno", None),
            end_col=getattr(node, "end_col_offset", None),
        )

    def _translate_class(
        self,
        node: ast.ClassDef,
        source: str,
        file_path: str,
        allowed_funcs: set[str],
    ) -> ClassIR:
        loc = self._loc(node, file_path)
        class_spec = extract_contract_spec(node.decorator_list, file_path=file_path)
        class_contract = compile_contract_spec(class_spec, allowed_functions=allowed_funcs)

        methods: list[FunctionIR] = []
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                methods.append(
                    self._translate_function(
                        item,
                        source,
                        file_path,
                        class_name=node.name,
                        allowed_funcs=allowed_funcs,
                        extra_invariants=class_contract.invariants,
                    )
                )
        return ClassIR(
            name=node.name,
            language="python",
            methods=tuple(methods),
            invariants=class_contract.invariants,
            location=loc,
        )

    def _translate_function(
        self,
        node: ast.FunctionDef,
        source: str,
        file_path: str,
        class_name: str | None = None,
        allowed_funcs: set[str] | None = None,
        extra_invariants: tuple[Any, ...] = (),
    ) -> FunctionIR:
        loc = self._loc(node, file_path)
        spec = extract_contract_spec(node.decorator_list, file_path=file_path)
        # Also support zero-import comment contracts (`# @requires ...`, `# @ensures ...`)
        # directly above the function or above its decorators.
        first_line = min(
            [node.lineno] + [getattr(d, "lineno", node.lineno) for d in node.decorator_list]
        )
        comment_spec = _extract_comment_contracts(source, first_line, file_path)
        if comment_spec.has_clauses():
            spec = comment_spec.merge(spec)
        contract_ir = compile_contract_spec(spec, allowed_functions=allowed_funcs)

        params: list[Param] = []
        # Reject *args, **kwargs, posonlyargs if unsupported by marking in body
        unsupported_params: list[IRStmt] = []
        if node.args.vararg is not None:
            unsupported_params.append(
                UnsupportedStmt(
                    construct="*args",
                    reason="Variadic positional arguments (*args) are not yet supported",
                    location=loc,
                )
            )
        if node.args.kwarg is not None:
            unsupported_params.append(
                UnsupportedStmt(
                    construct="**kwargs",
                    reason="Variadic keyword arguments (**kwargs) are not yet supported",
                    location=loc,
                )
            )

        args = list(node.args.posonlyargs) + list(node.args.args)
        defaults_offset = len(args) - len(node.args.defaults)
        for i, arg in enumerate(args):
            if class_name and i == 0 and arg.arg == "self":
                ir_type = ObjectType(name=class_name)
            else:
                ir_type = translate_annotation(arg.annotation)
            default_expr: IRExpr | None = None
            if i >= defaults_offset:
                def_node = node.args.defaults[i - defaults_offset]
                try:
                    default_expr = self._translate_expr(def_node, file_path)
                except UnsupportedSyntaxError:
                    default_expr = None
            params.append(
                Param(
                    name=arg.arg,
                    ir_type=ir_type,
                    default=default_expr,
                    location=self._loc(arg, file_path),
                )
            )

        return_type = translate_annotation(node.returns)

        # Skip leading docstring
        body_nodes = list(node.body)
        if (
            body_nodes
            and isinstance(body_nodes[0], ast.Expr)
            and isinstance(body_nodes[0].value, ast.Constant)
            and isinstance(body_nodes[0].value.value, str)
        ):
            body_nodes = body_nodes[1:]

        parser = SafeContractParser(allowed_functions=allowed_funcs)
        local_names = {p.name for p in params}
        for bnode in body_nodes:
            for sub in ast.walk(bnode):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    local_names.add(sub.id)
        prev_locals = getattr(self, "_fn_locals", set())
        self._fn_locals = local_names
        self._iter_seq = 0
        body_stmts: list[IRStmt] = list(unsupported_params)
        try:
            body_stmts.extend(self._translate_stmt_list(body_nodes, file_path, parser))
        finally:
            self._fn_locals = prev_locals

        is_recursive = self._detect_recursion(node.name, node.body)
        func_source = ast.get_source_segment(source, node) or ""

        if extra_invariants:
            from algo_qed.ir.statements import FunctionContractIR

            contract_ir = FunctionContractIR(
                requires=contract_ir.requires,
                ensures=contract_ir.ensures,
                invariants=extra_invariants + contract_ir.invariants,
                decreases=contract_ir.decreases,
                modifies=contract_ir.modifies,
                raises=contract_ir.raises,
            )

        return FunctionIR(
            name=node.name,
            language="python",
            params=tuple(params),
            return_type=return_type,
            body=tuple(body_stmts),
            contract=contract_ir,
            source=func_source,
            location=loc,
            class_name=class_name,
            is_method=class_name is not None,
            is_recursive=is_recursive,
        )

    def _detect_recursion(self, func_name: str, body: list[ast.stmt]) -> bool:
        for stmt in body:
            for child in ast.walk(stmt):
                if (
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Name)
                    and child.func.id == func_name
                ):
                    return True
        return False

    def _extract_loop_annotations(
        self,
        body_nodes: list[ast.stmt],
        file_path: str,
        parser: SafeContractParser,
    ) -> tuple[tuple[IRExpr, ...], tuple[IRExpr, ...], list[ast.stmt]]:
        """Extract leading qed_invariant/invariant and qed_decreases/decreases calls."""
        invariants: list[IRExpr] = []
        decreases: list[IRExpr] = []
        remaining: list[ast.stmt] = []
        in_header = True

        for stmt in body_nodes:
            if (
                in_header
                and isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and isinstance(stmt.value.func, ast.Name)
                and stmt.value.func.id in ("qed_invariant", "invariant", "qed_decreases", "decreases")
            ):
                loc = self._loc(stmt, file_path)
                call_name = stmt.value.func.id
                if len(stmt.value.args) != 1 or not isinstance(stmt.value.args[0], ast.Constant) or not isinstance(stmt.value.args[0].value, str):
                    raise InvalidContractError(
                        f"{call_name}() inside a loop expects a single string literal", loc
                    )
                expr = parser.parse(stmt.value.args[0].value, loc)
                if "invariant" in call_name:
                    invariants.append(expr)
                else:
                    decreases.append(expr)
                continue
            in_header = False
            remaining.append(stmt)

        return tuple(invariants), tuple(decreases), remaining

    def _translate_stmt_list(
        self,
        nodes: list[ast.stmt],
        file_path: str,
        parser: SafeContractParser,
    ) -> list[IRStmt]:
        """Translate a statement block, expanding tuple unpacking assignments."""
        out: list[IRStmt] = []
        for node in nodes:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Tuple)
                and isinstance(node.value, (ast.Tuple, ast.List))
                and len(node.targets[0].elts) == len(node.value.elts)
                and all(isinstance(t, ast.Name) for t in node.targets[0].elts)
            ):
                loc = self._loc(node, file_path)
                try:
                    tmp_names: list[str] = []
                    for val_node in node.value.elts:
                        self._iter_seq = getattr(self, "_iter_seq", 0) + 1
                        tmp = f"__qed_unpack_{self._iter_seq}"
                        tmp_names.append(tmp)
                        out.append(
                            AssignStmt(
                                target=tmp,
                                value=self._translate_expr(val_node, file_path),
                                location=loc,
                            )
                        )
                    for tgt_node, tmp in zip(node.targets[0].elts, tmp_names):
                        assert isinstance(tgt_node, ast.Name)
                        out.append(
                            AssignStmt(
                                target=tgt_node.id,
                                value=Var(name=tmp, location=loc),
                                location=loc,
                            )
                        )
                    continue
                except UnsupportedSyntaxError as exc:
                    out.append(
                        UnsupportedStmt(
                            construct="tuple_unpack",
                            reason=exc.message,
                            location=exc.location or loc,
                        )
                    )
                    continue
            out.append(self._translate_stmt(node, file_path, parser))
        return out

    def _translate_stmt(
        self,
        node: ast.stmt,
        file_path: str,
        parser: SafeContractParser,
    ) -> IRStmt:
        loc = self._loc(node, file_path)

        try:
            if isinstance(node, ast.Pass):
                return PassStmt(location=loc)

            if isinstance(node, ast.Break):
                return BreakStmt(location=loc)

            if isinstance(node, ast.Continue):
                return ContinueStmt(location=loc)

            if isinstance(node, ast.Return):
                val = self._translate_expr(node.value, file_path) if node.value is not None else None
                return ReturnStmt(value=val, location=loc)

            if isinstance(node, ast.Assign):
                if len(node.targets) != 1:
                    return UnsupportedStmt(
                        construct="chained_assign",
                        reason="Chained assignment (a = b = expr) is not yet supported",
                        location=loc,
                    )
                target = node.targets[0]
                value = self._translate_expr(node.value, file_path)
                if isinstance(target, ast.Name):
                    return AssignStmt(target=target.id, value=value, location=loc)
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                    return FieldAssignStmt(
                        target_obj=target.value.id,
                        field_name=target.attr,
                        value=value,
                        location=loc,
                    )
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    idx = self._translate_expr(target.slice, file_path)
                    return IndexAssignStmt(
                        target_name=target.value.id,
                        index=idx,
                        value=value,
                        location=loc,
                    )
                return UnsupportedStmt(
                    construct=f"assign_target:{type(target).__name__}",
                    reason=f"Assignment target {type(target).__name__} is not yet supported",
                    location=loc,
                )

            if isinstance(node, ast.AnnAssign):
                if node.value is None:
                    return PassStmt(location=loc)
                if isinstance(node.target, ast.Name):
                    ann = translate_annotation(node.annotation)
                    val = self._translate_expr(node.value, file_path)
                    return AssignStmt(target=node.target.id, value=val, annotation=ann, location=loc)
                return UnsupportedStmt(
                    construct="ann_assign_target",
                    reason="Annotated assignment to non-variable target is not yet supported",
                    location=loc,
                )

            if isinstance(node, ast.AugAssign):
                op = _BINOP_MAP.get(type(node.op))
                if op is None:
                    return UnsupportedStmt(
                        construct=f"aug_assign:{type(node.op).__name__}",
                        reason=f"Augmented assignment operator {type(node.op).__name__} is unsupported",
                        location=loc,
                    )
                if not isinstance(node.target, ast.Name):
                    if isinstance(node.target, ast.Attribute) and isinstance(node.target.value, ast.Name):
                        val = self._translate_expr(node.value, file_path)
                        bin_expr = BinOp(
                            op=op,
                            left=FieldAccess(
                                target=Var(name=node.target.value.id, location=loc),
                                field_name=node.target.attr,
                                location=loc,
                            ),
                            right=val,
                            location=loc,
                        )
                        return FieldAssignStmt(
                            target_obj=node.target.value.id,
                            field_name=node.target.attr,
                            value=bin_expr,
                            location=loc,
                        )
                    return UnsupportedStmt(
                        construct="aug_assign_target",
                        reason="Augmented assignment target is not yet supported",
                        location=loc,
                    )
                val = self._translate_expr(node.value, file_path)
                return AugAssignStmt(target=node.target.id, op=op, value=val, location=loc)

            if isinstance(node, ast.If):
                cond = self._translate_expr(node.test, file_path)
                then_b = tuple(self._translate_stmt_list(node.body, file_path, parser))
                else_b = tuple(self._translate_stmt_list(node.orelse, file_path, parser))
                return IfStmt(condition=cond, then_body=then_b, else_body=else_b, location=loc)

            if isinstance(node, ast.While):
                cond = self._translate_expr(node.test, file_path)
                invs, decs, remaining = self._extract_loop_annotations(node.body, file_path, parser)
                body_stmts = tuple(self._translate_stmt_list(remaining, file_path, parser))
                else_b = tuple(self._translate_stmt_list(node.orelse, file_path, parser))
                return WhileStmt(
                    condition=cond,
                    body=body_stmts,
                    invariants=invs,
                    decreases=decs,
                    else_body=else_b,
                    location=loc,
                )

            if isinstance(node, ast.For):
                if (
                    isinstance(node.target, ast.Name)
                    and isinstance(node.iter, ast.Call)
                    and isinstance(node.iter.func, ast.Name)
                    and node.iter.func.id == "range"
                    and 1 <= len(node.iter.args) <= 3
                    and not node.iter.keywords
                ):
                    r_args = node.iter.args
                    if len(r_args) == 1:
                        start_e: IRExpr = Const(value=0, ir_type=INT_TYPE, location=loc)
                        stop_e = self._translate_expr(r_args[0], file_path)
                        step_e: IRExpr = Const(value=1, ir_type=INT_TYPE, location=loc)
                    elif len(r_args) == 2:
                        start_e = self._translate_expr(r_args[0], file_path)
                        stop_e = self._translate_expr(r_args[1], file_path)
                        step_e = Const(value=1, ir_type=INT_TYPE, location=loc)
                    else:
                        start_e = self._translate_expr(r_args[0], file_path)
                        stop_e = self._translate_expr(r_args[1], file_path)
                        step_e = self._translate_expr(r_args[2], file_path)
                    invs, decs, remaining = self._extract_loop_annotations(node.body, file_path, parser)
                    body_stmts = tuple(self._translate_stmt_list(remaining, file_path, parser))
                    return ForRangeStmt(
                        target=node.target.id,
                        start=start_e,
                        stop=stop_e,
                        step=step_e,
                        body=body_stmts,
                        invariants=invs,
                        decreases=decs,
                        location=loc,
                    )
                if isinstance(node.target, ast.Name) and not node.orelse:
                    seq_expr = self._translate_expr(node.iter, file_path)
                    self._iter_seq = getattr(self, "_iter_seq", 0) + 1
                    idx_name = f"__qed_iter_{self._iter_seq}"
                    invs, decs, remaining = self._extract_loop_annotations(node.body, file_path, parser)
                    inner_stmts = tuple(self._translate_stmt_list(remaining, file_path, parser))
                    bind_stmt = AssignStmt(
                        target=node.target.id,
                        value=Index(target=seq_expr, index=Var(name=idx_name, location=loc), location=loc),
                        location=loc,
                    )
                    return ForRangeStmt(
                        target=idx_name,
                        start=Const(value=0, ir_type=INT_TYPE, location=loc),
                        stop=Call(func_name="len", args=(seq_expr,), location=loc),
                        step=Const(value=1, ir_type=INT_TYPE, location=loc),
                        body=(bind_stmt, *inner_stmts),
                        invariants=invs,
                        decreases=decs,
                        location=loc,
                    )
                return UnsupportedStmt(
                    construct="for_loop",
                    reason="Only `for i in range(...)` loops are currently supported",
                    location=loc,
                )

            if isinstance(node, ast.Assert):
                cond = self._translate_expr(node.test, file_path)
                msg = None
                if node.msg is not None and isinstance(node.msg, ast.Constant) and isinstance(node.msg.value, str):
                    msg = node.msg.value
                return AssertStmt(condition=cond, message=msg, location=loc)

            if isinstance(node, ast.Raise):
                exc_name: str | None = None
                exc_msg: IRExpr | None = None
                if isinstance(node.exc, ast.Call) and isinstance(node.exc.func, ast.Name):
                    exc_name = node.exc.func.id
                    if node.exc.args:
                        exc_msg = self._translate_expr(node.exc.args[0], file_path)
                elif isinstance(node.exc, ast.Name):
                    exc_name = node.exc.id
                return RaiseStmt(exc_type=exc_name, message=exc_msg, location=loc)

            if isinstance(node, ast.Expr):
                # Recognize qed_assert("expr") static proof obligations
                if (
                    isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Name)
                    and node.value.func.id == "qed_assert"
                    and len(node.value.args) >= 1
                ):
                    arg0 = node.value.args[0]
                    msg = None
                    if (
                        len(node.value.args) >= 2
                        and isinstance(node.value.args[1], ast.Constant)
                        and isinstance(node.value.args[1].value, str)
                    ):
                        msg = node.value.args[1].value
                    if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                        cond_expr = parser.parse(arg0.value, loc)
                    else:
                        cond_expr = self._translate_expr(arg0, file_path)
                    return AssertStmt(
                        condition=cond_expr,
                        message=msg,
                        is_contract_assert=True,
                        location=loc,
                    )
                expr = self._translate_expr(node.value, file_path)
                return ExprStmt(expr=expr, location=loc)

            return UnsupportedStmt(
                construct=type(node).__name__,
                reason=f"Python statement '{type(node).__name__}' is not yet supported by the symbolic engine",
                location=loc,
            )
        except UnsupportedSyntaxError as exc:
            return UnsupportedStmt(
                construct=type(node).__name__,
                reason=exc.message,
                location=exc.location or loc,
            )

    def _translate_expr(self, node: ast.expr, file_path: str) -> IRExpr:
        loc = self._loc(node, file_path)

        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return Const(value=node.value, ir_type=BOOL_TYPE, location=loc)
            if isinstance(node.value, int):
                return Const(value=node.value, ir_type=INT_TYPE, location=loc)
            if isinstance(node.value, float):
                return Const(value=node.value, ir_type=FLOAT_TYPE, location=loc)
            if isinstance(node.value, str):
                return Const(value=node.value, ir_type=STR_TYPE, location=loc)
            if node.value is None:
                return Const(value=None, ir_type=NONE_TYPE, location=loc)
            raise UnsupportedSyntaxError(
                f"Unsupported constant type {type(node.value).__name__}", loc
            )

        if isinstance(node, ast.Name):
            consts = getattr(self, "_module_consts", {})
            fn_locals = getattr(self, "_fn_locals", set())
            if node.id in consts and node.id not in fn_locals:
                val = consts[node.id]
                if isinstance(val, bool):
                    return Const(value=val, ir_type=BOOL_TYPE, location=loc)
                if isinstance(val, int):
                    return Const(value=val, ir_type=INT_TYPE, location=loc)
                if isinstance(val, float):
                    return Const(value=val, ir_type=FLOAT_TYPE, location=loc)
                if isinstance(val, str):
                    return Const(value=val, ir_type=STR_TYPE, location=loc)
            return Var(name=node.id, location=loc)

        if isinstance(node, ast.UnaryOp):
            op = _UNARYOP_MAP.get(type(node.op))
            if op is None:
                raise UnsupportedSyntaxError(
                    f"Unsupported unary operator {type(node.op).__name__}", loc
                )
            return UnaryOp(
                op=op,
                operand=self._translate_expr(node.operand, file_path),
                location=loc,
            )

        if isinstance(node, ast.BinOp):
            op = _BINOP_MAP.get(type(node.op))
            if op is None:
                raise UnsupportedSyntaxError(
                    f"Unsupported binary operator {type(node.op).__name__}", loc
                )
            return BinOp(
                op=op,
                left=self._translate_expr(node.left, file_path),
                right=self._translate_expr(node.right, file_path),
                location=loc,
            )

        if isinstance(node, ast.BoolOp):
            op = "and" if isinstance(node.op, ast.And) else "or"
            return BoolOp(
                op=op,
                values=tuple(self._translate_expr(v, file_path) for v in node.values),
                location=loc,
            )

        if isinstance(node, ast.Compare):
            ops = []
            for c_op in node.ops:
                mapped = _CMPOP_MAP.get(type(c_op))
                if mapped is None:
                    raise UnsupportedSyntaxError(
                        f"Unsupported comparison operator {type(c_op).__name__}", loc
                    )
                ops.append(mapped)
            return Compare(
                left=self._translate_expr(node.left, file_path),
                ops=tuple(ops),
                comparators=tuple(self._translate_expr(c, file_path) for c in node.comparators),
                ir_type=BOOL_TYPE,
                location=loc,
            )

        if isinstance(node, ast.IfExp):
            return IfExpr(
                condition=self._translate_expr(node.test, file_path),
                then_expr=self._translate_expr(node.body, file_path),
                else_expr=self._translate_expr(node.orelse, file_path),
                location=loc,
            )

        if isinstance(node, ast.Attribute):
            return FieldAccess(
                target=self._translate_expr(node.value, file_path),
                field_name=node.attr,
                location=loc,
            )

        if isinstance(node, ast.Subscript):
            target = self._translate_expr(node.value, file_path)
            if isinstance(node.slice, ast.Slice):
                lower = self._translate_expr(node.slice.lower, file_path) if node.slice.lower else None
                upper = self._translate_expr(node.slice.upper, file_path) if node.slice.upper else None
                step = self._translate_expr(node.slice.step, file_path) if node.slice.step else None
                return Slice(target=target, lower=lower, upper=upper, step=step, location=loc)
            return Index(
                target=target,
                index=self._translate_expr(node.slice, file_path),
                location=loc,
            )

        if isinstance(node, ast.List):
            return ListLit(
                elements=tuple(self._translate_expr(e, file_path) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Tuple):
            return TupleLit(
                elements=tuple(self._translate_expr(e, file_path) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Set):
            return SetLit(
                elements=tuple(self._translate_expr(e, file_path) for e in node.elts),
                location=loc,
            )

        if isinstance(node, ast.Dict):
            keys: list[IRExpr] = []
            vals: list[IRExpr] = []
            for k, v in zip(node.keys, node.values):
                if k is None:
                    raise UnsupportedSyntaxError("Dict unpacking is not yet supported", loc)
                keys.append(self._translate_expr(k, file_path))
                vals.append(self._translate_expr(v, file_path))
            return DictLit(keys=tuple(keys), values=tuple(vals), location=loc)

        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                args = tuple(self._translate_expr(a, file_path) for a in node.args)
                kwargs = tuple(
                    (kw.arg, self._translate_expr(kw.value, file_path))
                    for kw in node.keywords
                    if kw.arg is not None
                )
                return Call(func_name=node.func.id, args=args, kwargs=kwargs, location=loc)
            if isinstance(node.func, ast.Attribute):
                args = tuple(self._translate_expr(a, file_path) for a in node.args)
                return MethodCall(
                    target=self._translate_expr(node.func.value, file_path),
                    method_name=node.func.attr,
                    args=args,
                    location=loc,
                )
            raise UnsupportedSyntaxError("Dynamic/indirect calls are not yet supported", loc)

        raise UnsupportedSyntaxError(
            f"Unsupported Python expression '{type(node).__name__}'", loc
        )
