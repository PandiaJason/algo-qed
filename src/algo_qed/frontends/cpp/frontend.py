"""Real C++ frontend backed by Clang's `-Xclang -ast-dump=json`.

Parses C++ source statically (never links or executes) and extracts
doc-comment contracts (`// @requires ...`, `// @ensures ...`) directly above
each function declaration. Maps fixed-width C++ integer types (`int`, `int32_t`,
`int64_t`, `uint32_t`, `uint64_t`, etc.) to Z3 bit-vectors so signed overflow UB,
unsigned wraparound, and division-by-zero checks are verified mathematically.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

from algo_qed.contracts.parser import SafeContractParser
from algo_qed.diagnostics.errors import BackendUnavailableError, UnsupportedSyntaxError
from algo_qed.frontends.base import LanguageFrontend
from algo_qed.ir.expressions import (
    BinOp,
    BoolOp,
    Call,
    Compare,
    Const,
    IRExpr,
    UnaryOp,
    Var,
)
from algo_qed.ir.locations import SourceLocation
from algo_qed.ir.statements import (
    AssignStmt,
    AugAssignStmt,
    FunctionContractIR,
    FunctionIR,
    IfStmt,
    IRStmt,
    ModuleIR,
    Param,
    PassStmt,
    ReturnStmt,
    UnsupportedStmt,
)
from algo_qed.ir.types import (
    BOOL_TYPE,
    NONE_TYPE,
    UNKNOWN_TYPE,
    FloatType,
    IntType,
    IRType,
)


def _map_cpp_type(qual_type: str) -> IRType:
    qt = qual_type.replace("const ", "").strip()
    if qt in ("int", "signed", "signed int", "int32_t", "std::int32_t"):
        return IntType(bit_width=32, signed=True)
    if qt in ("long", "long int", "long long", "long long int", "int64_t", "std::int64_t"):
        return IntType(bit_width=64, signed=True)
    if qt in ("unsigned", "unsigned int", "uint32_t", "std::uint32_t"):
        return IntType(bit_width=32, signed=False)
    if qt in (
        "unsigned long",
        "unsigned long int",
        "unsigned long long",
        "unsigned long long int",
        "uint64_t",
        "std::uint64_t",
    ):
        return IntType(bit_width=64, signed=False)
    if qt in ("short", "short int", "int16_t", "std::int16_t"):
        return IntType(bit_width=16, signed=True)
    if qt in ("unsigned short", "uint16_t", "std::uint16_t"):
        return IntType(bit_width=16, signed=False)
    if qt in ("int8_t", "std::int8_t", "signed char"):
        return IntType(bit_width=8, signed=True)
    if qt in ("uint8_t", "std::uint8_t", "unsigned char"):
        return IntType(bit_width=8, signed=False)
    if qt == "bool":
        return BOOL_TYPE
    if qt == "float":
        return FloatType(bit_width=32)
    if qt == "double":
        return FloatType(bit_width=64)
    if qt == "void":
        return NONE_TYPE
    return UNKNOWN_TYPE


def _extract_return_type(fn_qual_type: str) -> IRType:
    # e.g. "int (int, int)" -> "int"
    idx = fn_qual_type.find("(")
    if idx > 0:
        return _map_cpp_type(fn_qual_type[:idx].strip())
    return UNKNOWN_TYPE


def _normalize_cpp_contract(raw: str) -> str:
    out = re.sub(r"\btrue\b", "True", raw)
    out = re.sub(r"\bfalse\b", "False", out)
    return out


def _extract_preceding_contracts(lines: list[str], fn_line: int) -> dict[str, list[str]]:
    """Scan contiguous `//` comment lines immediately above `fn_line` (1-based)."""
    reqs: list[str] = []
    enss: list[str] = []
    mods: list[str] = []
    idx = fn_line - 2  # 0-based index of line directly above function
    collected: list[str] = []
    while idx >= 0:
        stripped = lines[idx].strip()
        if stripped.startswith("//"):
            collected.append(stripped[2:].strip())
            idx -= 1
        else:
            break
    for text in reversed(collected):
        if text.startswith("@requires "):
            reqs.append(text[len("@requires ") :].strip())
        elif text.startswith("@ensures "):
            enss.append(text[len("@ensures ") :].strip())
        elif text.startswith("@modifies "):
            mods.append(text[len("@modifies ") :].strip())
    return {"requires": reqs, "ensures": enss, "modifies": mods}


def _node_line(node: dict[str, Any], default: int = 1) -> int:
    loc = node.get("loc", {})
    if "line" in loc:
        return int(loc["line"])
    rng = node.get("range", {}).get("begin", {})
    if "line" in rng:
        return int(rng["line"])
    return default


class CppFrontend(LanguageFrontend):
    """Real C++ frontend using `clang++ -Xclang -ast-dump=json`."""

    language = "cpp"

    def parse_source(self, source: str, file_path: str = "<string>.cpp") -> ModuleIR:
        clang_bin = shutil.which("clang++") or shutil.which("clang")
        if not clang_bin:
            raise BackendUnavailableError(
                "Clang (`clang++`) not found on PATH; cannot parse C++ source files."
            )

        proc = subprocess.run(
            [
                clang_bin,
                "-x",
                "c++",
                "-std=c++17",
                "-fsyntax-only",
                "-Xclang",
                "-ast-dump=json",
                "-",
            ],
            input=source,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise UnsupportedSyntaxError(
                f"Clang parser failed: {proc.stderr.strip()[:500]}"
            )

        ast_json = json.loads(proc.stdout)
        lines = source.splitlines()
        parser = SafeContractParser()
        funcs: list[FunctionIR] = []

        for decl in ast_json.get("inner", []):
            if decl.get("kind") != "FunctionDecl":
                continue
            # Skip functions defined in included system headers
            decl_file = decl.get("loc", {}).get("file")
            if decl_file is not None and decl_file not in ("<stdin>", file_path):
                continue
            inner = decl.get("inner", [])
            body_node = next((n for n in inner if n.get("kind") == "CompoundStmt"), None)
            if body_node is None:
                continue

            fn_line = _node_line(decl, 1)
            fn_loc = SourceLocation(file=file_path, line=fn_line)
            fn_name = decl.get("name", "<anon>")
            params: list[Param] = []
            for p in inner:
                if p.get("kind") == "ParmVarDecl":
                    p_type = _map_cpp_type(p.get("type", {}).get("qualType", ""))
                    params.append(
                        Param(
                            name=p.get("name", ""),
                            ir_type=p_type,
                            location=SourceLocation(file=file_path, line=_node_line(p, fn_line)),
                        )
                    )

            ret_type = _extract_return_type(decl.get("type", {}).get("qualType", ""))
            c_raw = _extract_preceding_contracts(lines, fn_line)
            req_ir = tuple(
                (raw, parser.parse(_normalize_cpp_contract(raw), fn_loc), fn_loc)
                for raw in c_raw["requires"]
            )
            ens_ir = tuple(
                (raw, parser.parse(_normalize_cpp_contract(raw), fn_loc), fn_loc)
                for raw in c_raw["ensures"]
            )
            contract = FunctionContractIR(
                requires=req_ir,
                ensures=ens_ir,
                modifies=tuple(c_raw["modifies"]),
            )

            body_stmts = tuple(
                self._translate_stmt(st, file_path, fn_line)
                for st in body_node.get("inner", [])
            )
            funcs.append(
                FunctionIR(
                    name=fn_name,
                    language="cpp",
                    params=tuple(params),
                    return_type=ret_type,
                    body=body_stmts,
                    contract=contract,
                    source=source,
                    location=fn_loc,
                )
            )

        return ModuleIR(
            name=file_path,
            language="cpp",
            file_path=file_path,
            functions=tuple(funcs),
            source=source,
        )

    def _translate_stmt(self, node: dict[str, Any], file_path: str, cur_line: int) -> IRStmt:
        line = _node_line(node, cur_line)
        loc = SourceLocation(file=file_path, line=line)
        kind = node.get("kind", "")

        try:
            if kind == "NullStmt":
                return PassStmt(location=loc)

            if kind == "ReturnStmt":
                inner = node.get("inner", [])
                val = self._translate_expr(inner[0], file_path, line) if inner else None
                return ReturnStmt(value=val, location=loc)

            if kind == "DeclStmt":
                inner = node.get("inner", [])
                if len(inner) == 1 and inner[0].get("kind") == "VarDecl":
                    vd = inner[0]
                    vd_inner = vd.get("inner", [])
                    if vd_inner:
                        val = self._translate_expr(vd_inner[0], file_path, line)
                        ann = _map_cpp_type(vd.get("type", {}).get("qualType", ""))
                        return AssignStmt(
                            target=vd.get("name", ""),
                            value=val,
                            annotation=ann,
                            location=loc,
                        )
                    return PassStmt(location=loc)
                return UnsupportedStmt(
                    construct="cpp_decl",
                    reason="Multi-variable or non-VarDecl declaration not yet supported",
                    location=loc,
                )

            if kind == "BinaryOperator":
                op = node.get("opcode", "")
                inner = node.get("inner", [])
                if len(inner) == 2 and op in ("=", "+=", "-=", "*=", "/=", "%="):
                    lhs = inner[0]
                    if lhs.get("kind") == "DeclRefExpr":
                        target = lhs.get("referencedDecl", {}).get("name", "")
                        val = self._translate_expr(inner[1], file_path, line)
                        if op == "=":
                            return AssignStmt(target=target, value=val, location=loc)
                        return AugAssignStmt(target=target, op=op[0], value=val, location=loc)
                return UnsupportedStmt(
                    construct=f"cpp_bin_stmt:{op}",
                    reason=f"C++ statement operator '{op}' is not yet supported",
                    location=loc,
                )

            if kind == "IfStmt":
                inner = node.get("inner", [])
                if len(inner) >= 2:
                    cond = self._translate_expr(inner[0], file_path, line)
                    then_b = self._translate_block(inner[1], file_path, line)
                    else_b = (
                        self._translate_block(inner[2], file_path, line) if len(inner) >= 3 else ()
                    )
                    return IfStmt(condition=cond, then_body=then_b, else_body=else_b, location=loc)

            if kind == "CompoundStmt":
                return UnsupportedStmt(
                    construct="nested_block",
                    reason="Standalone nested CompoundStmt not yet supported",
                    location=loc,
                )

            return UnsupportedStmt(
                construct=f"cpp:{kind}",
                reason=f"C++ statement '{kind}' is not yet supported",
                location=loc,
            )
        except UnsupportedSyntaxError as exc:
            return UnsupportedStmt(
                construct=f"cpp:{kind}",
                reason=exc.message,
                location=exc.location or loc,
            )

    def _translate_block(
        self, node: dict[str, Any], file_path: str, cur_line: int
    ) -> tuple[IRStmt, ...]:
        if node.get("kind") == "CompoundStmt":
            return tuple(
                self._translate_stmt(s, file_path, cur_line) for s in node.get("inner", [])
            )
        return (self._translate_stmt(node, file_path, cur_line),)

    def _translate_expr(self, node: dict[str, Any], file_path: str, cur_line: int) -> IRExpr:
        line = _node_line(node, cur_line)
        loc = SourceLocation(file=file_path, line=line)
        kind = node.get("kind", "")

        if kind in ("ImplicitCastExpr", "ParenExpr", "CXXStaticCastExpr"):
            inner = node.get("inner", [])
            if inner:
                return self._translate_expr(inner[0], file_path, line)

        if kind == "IntegerLiteral":
            raw = node.get("value", "0")
            return Const(
                value=int(raw),
                ir_type=_map_cpp_type(node.get("type", {}).get("qualType", "int")),
                location=loc,
            )

        if kind == "CXXBoolLiteralExpr":
            return Const(value=bool(node.get("value", False)), ir_type=BOOL_TYPE, location=loc)

        if kind == "FloatingLiteral":
            return Const(
                value=float(node.get("value", 0.0)),
                ir_type=_map_cpp_type(node.get("type", {}).get("qualType", "double")),
                location=loc,
            )

        if kind == "DeclRefExpr":
            ref = node.get("referencedDecl", {})
            return Var(
                name=ref.get("name", ""),
                ir_type=_map_cpp_type(node.get("type", {}).get("qualType", "")),
                location=loc,
            )

        if kind == "UnaryOperator":
            op = node.get("opcode", "")
            inner = node.get("inner", [])
            if op in ("-", "+", "!") and inner:
                mapped = "not" if op == "!" else op
                return UnaryOp(
                    op=mapped,
                    operand=self._translate_expr(inner[0], file_path, line),
                    location=loc,
                )
            raise UnsupportedSyntaxError(f"Unsupported C++ unary operator '{op}'", loc)

        if kind == "BinaryOperator":
            op = node.get("opcode", "")
            inner = node.get("inner", [])
            if len(inner) == 2:
                left = self._translate_expr(inner[0], file_path, line)
                right = self._translate_expr(inner[1], file_path, line)
                if op == "&&":
                    return BoolOp(op="and", values=(left, right), location=loc)
                if op == "||":
                    return BoolOp(op="or", values=(left, right), location=loc)
                if op in ("==", "!=", "<", "<=", ">", ">="):
                    return Compare(
                        left=left,
                        ops=(op,),
                        comparators=(right,),
                        location=loc,
                        ir_type=BOOL_TYPE,
                    )
                if op in ("+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"):
                    return BinOp(op=op, left=left, right=right, location=loc)
            raise UnsupportedSyntaxError(f"Unsupported C++ binary operator '{op}'", loc)

        if kind == "CallExpr":
            inner = node.get("inner", [])
            if inner:
                callee = self._translate_expr(inner[0], file_path, line)
                if isinstance(callee, Var):
                    args = tuple(
                        self._translate_expr(a, file_path, line) for a in inner[1:]
                    )
                    return Call(func_name=callee.name, args=args, location=loc)
            raise UnsupportedSyntaxError("Unsupported indirect C++ call", loc)

        raise UnsupportedSyntaxError(f"Unsupported C++ expression '{kind}'", loc)
