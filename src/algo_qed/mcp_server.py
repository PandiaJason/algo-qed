"""Zero-dependency stdio MCP server for ALGO(qed).

Implements the Model Context Protocol (JSON-RPC 2.0 over stdio) so AI agents
and editors can call ALGO(qed) deterministically for formal verification.
The AI never determines the verification status — only Z3 does.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from algo_qed.__version__ import PRODUCT_NAME, __version__
from algo_qed.api.public import verify_cpp_source, verify_file, verify_go_source, verify_source
from algo_qed.frontends.python import PythonFrontend
from algo_qed.machine import validate_translation

_TOOLS: list[dict[str, Any]] = [
    {
        "name": "verify_source",
        "description": "Formally verify Python, Go, or C++ source code with contracts using Z3.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Source code to verify."},
                "language": {
                    "type": "string",
                    "enum": ["python", "go", "cpp"],
                    "default": "python",
                },
                "function": {"type": "string", "description": "Optional single function name."},
                "float_mode": {
                    "type": "string",
                    "enum": ["real", "ieee754"],
                    "default": "real",
                },
                "export_smtlib": {"type": "boolean", "default": False},
            },
            "required": ["source"],
        },
    },
    {
        "name": "verify_file",
        "description": "Formally verify all contracted functions in a .py, .go, or .cpp file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to source file."},
                "function": {"type": "string"},
                "float_mode": {
                    "type": "string",
                    "enum": ["real", "ieee754"],
                    "default": "real",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "validate_asm",
        "description": "Compile a pure-integer Python function to the minimal 64-bit ISA and prove equivalence via Z3.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Python source code."},
                "function": {"type": "string", "description": "Function name."},
            },
            "required": ["source", "function"],
        },
    },
]


def handle_mcp_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single MCP JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
    method = req.get("method", "")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "algo-qed", "version": __version__},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": _TOOLS},
        }

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            if name == "verify_source":
                lang = args.get("language", "python")
                src = args["source"]
                fn = args.get("function")
                fm = args.get("float_mode", "real")
                smt = bool(args.get("export_smtlib", False))
                if lang == "go":
                    reps = verify_go_source(src, function=fn, float_mode=fm, export_smtlib=smt)
                elif lang == "cpp":
                    reps = verify_cpp_source(src, function=fn, float_mode=fm, export_smtlib=smt)
                else:
                    reps = verify_source(src, function=fn, float_mode=fm, export_smtlib=smt)
                payload = [r.to_dict() for r in reps]
            elif name == "verify_file":
                reps = verify_file(
                    args["path"],
                    function=args.get("function"),
                    float_mode=args.get("float_mode", "real"),
                )
                payload = [r.to_dict() for r in reps]
            elif name == "validate_asm":
                mod = PythonFrontend().parse_source(args["source"])
                target = next((f for f in mod.functions if f.name == args["function"]), None)
                if target is None:
                    raise ValueError(f"Function '{args['function']}' not found")
                payload = validate_translation(target).to_dict()
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {name}"},
                }

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"{PRODUCT_NAME} error: {exc}"}],
                    "isError": True,
                },
            }

    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> int:
    """Run the MCP server loop over stdin/stdout (newline-delimited JSON-RPC 2.0)."""
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            req = json.loads(stripped)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_mcp_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0
