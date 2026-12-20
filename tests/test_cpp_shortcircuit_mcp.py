"""Tests for C++ Clang frontend, short-circuit safety guards, and stdio MCP server."""

import json
from pathlib import Path

from algo_qed import VerificationStatus, verify_file, verify_source
from algo_qed.mcp_server import handle_mcp_request


def test_real_cpp_frontend_and_overflow_ub_detection():
    cpp_file = Path(__file__).resolve().parent.parent / "examples" / "cpp_math.cpp"
    reports = verify_file(cpp_file)
    by_name = {r.function_name: r for r in reports}

    assert by_name["double_safe"].status == VerificationStatus.VERIFIED
    assert by_name["safe_add"].status == VerificationStatus.VERIFIED
    assert by_name["ucompare_high_bit"].status == VerificationStatus.VERIFIED
    assert by_name["double_overflow_ub"].status == VerificationStatus.DISPROVEN
    assert by_name["double_overflow_ub"].counterexamples[0].inputs["x"] >= 1073741824


def test_short_circuit_safety_guards_and_order_sensitivity():
    # Guarded `and`: must NOT emit false-positive division-by-zero
    safe_and = verify_source(
        '''
@ensures("result == 0 or result == 1")
def safe_div_and(a: int, b: int) -> int:
    if b != 0 and a // b > 0:
        return 1
    return 0
'''
    )[0]
    assert safe_and.status == VerificationStatus.VERIFIED

    # Guarded `or`: when b == 0 short-circuits, RHS is not evaluated
    safe_or = verify_source(
        '''
@ensures("result == 0 or result == 1")
def safe_div_or(a: int, b: int) -> int:
    if b == 0 or a // b > 0:
        return 1
    return 0
'''
    )[0]
    assert safe_or.status == VerificationStatus.VERIFIED

    # Reversed order: division runs BEFORE guard -> MUST be DISPROVEN!
    unsafe_order = verify_source(
        '''
@ensures("result == 0 or result == 1")
def unsafe_div_order(a: int, b: int) -> int:
    if a // b > 0 and b != 0:
        return 1
    return 0
'''
    )[0]
    assert unsafe_order.status == VerificationStatus.DISPROVEN


def test_mcp_server_initialize_list_and_verify_tools():
    init = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init is not None
    assert init["result"]["serverInfo"]["name"] == "algo-qed"

    tools = handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert tools is not None
    names = {t["name"] for t in tools["result"]["tools"]}
    assert {"verify_source", "verify_file", "validate_asm"} <= names

    call_py = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "verify_source",
                "arguments": {
                    "language": "python",
                    "source": (
                        '@requires("x >= 0")\n'
                        '@ensures("result == x * 2")\n'
                        "def double(x: int) -> int:\n"
                        "    return x * 2\n"
                    ),
                },
            },
        }
    )
    assert call_py is not None
    assert call_py["result"]["isError"] is False
    data = json.loads(call_py["result"]["content"][0]["text"])
    assert data[0]["status"] == "VERIFIED"

    call_asm = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "validate_asm",
                "arguments": {
                    "source": "def f(x: int) -> int:\n    return x * 2\n",
                    "function": "f",
                },
            },
        }
    )
    assert call_asm is not None
    asm_data = json.loads(call_asm["result"]["content"][0]["text"])
    assert asm_data["status"] == "EQUIVALENT"
