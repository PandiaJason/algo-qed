"""Real Go language frontend backed by Go's standard library `go/parser` + `go/ast`.

Translates Go functions with doc-comment contracts (`// @requires ...`,
`// @ensures ...`) into ALGO(qed)'s universal typed IR with fixed-width
bit-vector integer types (`int32`/`int64`/`int`), enabling formal verification
of Go arithmetic, branching, division-by-zero, and signed integer overflow.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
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
    FLOAT_TYPE,
    NONE_TYPE,
    STR_TYPE,
    UNKNOWN_TYPE,
    FloatType,
    IntType,
    IRType,
)

_GO_HELPER = Path(__file__).resolve().parent / "go_ast_dump.go"

_GO_TYPE_MAP: dict[str, IRType] = {
    "int": IntType(bit_width=64, signed=True),
    "int64": IntType(bit_width=64, signed=True),
    "int32": IntType(bit_width=32, signed=True),
    "int16": IntType(bit_width=16, signed=True),
    "int8": IntType(bit_width=8, signed=True),
    "uint": IntType(bit_width=64, signed=False),
    "uint64": IntType(bit_width=64, signed=False),
    "uint32": IntType(bit_width=32, signed=False),
    "uint16": IntType(bit_width=16, signed=False),
    "uint8": IntType(bit_width=8, signed=False),
    "byte": IntType(bit_width=8, signed=False),
    "bool": BOOL_TYPE,
    "float64": FloatType(bit_width=64),
    "float32": FloatType(bit_width=32),
    "string": STR_TYPE,
    "None": NONE_TYPE,
}


def _map_go_type(name: str) -> IRType:
    return _GO_TYPE_MAP.get(name, UNKNOWN_TYPE)


class GoFrontend(LanguageFrontend):
    """Real Go frontend using `go/parser` and `go/ast`."""

    language = "go"

    def parse_source(self, source: str, file_path: str = "<string>.go") -> ModuleIR:
        go_bin = shutil.which("go")
        if not go_bin:
            raise BackendUnavailableError(
                "Go toolchain (`go`) not found on PATH; cannot parse Go source files."
            )
        if not _GO_HELPER.exists():
            raise BackendUnavailableError(f"Missing Go AST helper: {_GO_HELPER}")

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".go.src", encoding="utf-8", delete=True
        ) as tmp:
            tmp.write(source)
            tmp.flush()
            proc = subprocess.run(
                [go_bin, "run", str(_GO_HELPER), tmp.name],
                capture_output=True,
                text=True,
                timeout=30,
            )

        if proc.returncode != 0:
            raise UnsupportedSyntaxError(
                f"Go parser failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )

        data = json.loads(proc.stdout)
        parser = SafeContractParser()
        funcs: list[FunctionIR] = []

        for fn_data in data.get("functions", []):
            fn_loc = SourceLocation(file=file_path, line=int(fn_data.get("line", 1)))
            params = tuple(
                Param(
                    name=p["name"],
                    ir_type=_map_go_type(p.get("type", "unknown")),
                    location=SourceLocation(file=file_path, line=int(p.get("line", 1))),
                )
                for p in fn_data.get("params", [])
            )
            ret_type = _map_go_type(fn_data.get("return_type", "None"))

            c_data = fn_data.get("contract", {})
            def _normalize_go_contract(raw: str) -> str:
                import re
                out = re.sub(r"\btrue\b", "True", raw)
                out = re.sub(r"\bfalse\b", "False", out)
                return out
            req_ir = tuple(
                (raw, parser.parse(_normalize_go_contract(raw), fn_loc), fn_loc)
                for raw in c_data.get("requires", [])
            )
            ens_ir = tuple(
                (raw, parser.parse(_normalize_go_contract(raw), fn_loc), fn_loc)
                for raw in c_data.get("ensures", [])
            )
            contract = FunctionContractIR(
                requires=req_ir,
                ensures=ens_ir,
                modifies=tuple(c_data.get("modifies", [])),
            )

            body = tuple(
                self._translate_stmt(st, file_path) for st in fn_data.get("body", [])
            )
            funcs.append(
                FunctionIR(
                    name=fn_data["name"],
                    language="go",
                    params=params,
                    return_type=ret_type,
                    body=body,
                    contract=contract,
                    source=source,
                    location=fn_loc,
                )
            )

        return ModuleIR(
            name=file_path,
            language="go",
            file_path=file_path,
            functions=tuple(funcs),
            source=source,
        )

    def _translate_stmt(self, node: dict[str, Any], file_path: str) -> IRStmt:
        loc = SourceLocation(file=file_path, line=int(node.get("line", 1)))
        kind = node.get("kind")

        if kind == "pass":
            return PassStmt(location=loc)
        if kind == "return":
            val = self._translate_expr(node["value"], file_path) if node.get("value") else None
            return ReturnStmt(value=val, location=loc)
        if kind == "assign":
            tok = node.get("tok", "=")
            val = self._translate_expr(node["value"], file_path)
            if tok in ("=", ":="):
                return AssignStmt(target=node["target"], value=val, location=loc)
            if tok in ("+=", "-=", "*=", "/=", "%="):
                return AugAssignStmt(target=node["target"], op=tok[0], value=val, location=loc)
            return UnsupportedStmt(
                construct=f"go_assign:{tok}",
                reason=f"Go assignment operator '{tok}' is not yet supported",
                location=loc,
            )
        if kind == "if":
            cond = self._translate_expr(node["cond"], file_path)
            then_b = tuple(self._translate_stmt(s, file_path) for s in node.get("then", []))
            else_b = tuple(self._translate_stmt(s, file_path) for s in node.get("else", []))
            return IfStmt(condition=cond, then_body=then_b, else_body=else_b, location=loc)

        return UnsupportedStmt(
            construct=str(node.get("construct", kind)),
            reason=f"Go statement '{node.get('construct', kind)}' is not yet supported",
            location=loc,
        )

    def _translate_expr(self, node: dict[str, Any], file_path: str) -> IRExpr:
        loc = SourceLocation(file=file_path, line=int(node.get("line", 1)))
        kind = node.get("kind")

        if kind == "lit":
            lk = node.get("lit_kind")
            raw = node.get("value", "")
            if lk == "INT":
                return Const(value=int(raw, 0), ir_type=IntType(bit_width=64), location=loc)
            if lk == "FLOAT":
                return Const(value=float(raw), ir_type=FLOAT_TYPE, location=loc)
            if lk == "STRING":
                return Const(value=raw.strip('"'), ir_type=STR_TYPE, location=loc)
            raise UnsupportedSyntaxError(f"Unsupported Go literal kind '{lk}'", loc)
        if kind == "bool":
            return Const(value=bool(node["value"]), ir_type=BOOL_TYPE, location=loc)
        if kind == "ident":
            return Var(name=node["name"], location=loc)
        if kind == "unary":
            op = node["op"]
            if op == "!":
                op = "not"
            return UnaryOp(op=op, operand=self._translate_expr(node["x"], file_path), location=loc)
        if kind == "binary":
            op = node["op"]
            left = self._translate_expr(node["left"], file_path)
            right = self._translate_expr(node["right"], file_path)
            if op == "&&":
                return BoolOp(op="and", values=(left, right), location=loc)
            if op == "||":
                return BoolOp(op="or", values=(left, right), location=loc)
            if op in ("==", "!=", "<", "<=", ">", ">="):
                return Compare(left=left, ops=(op,), comparators=(right,), location=loc, ir_type=BOOL_TYPE)
            return BinOp(op=op, left=left, right=right, location=loc)
        if kind == "call":
            args = tuple(self._translate_expr(a, file_path) for a in node.get("args", []))
            return Call(func_name=node["name"], args=args, location=loc)

        raise UnsupportedSyntaxError(
            f"Unsupported Go expression '{node.get('construct', kind)}'", loc
        )
