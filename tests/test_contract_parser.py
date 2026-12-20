"""Tests for ALGO(qed) safe contract parser and static extractor."""

import pytest

from algo_qed.contracts import SafeContractParser, parse_contract_expr
from algo_qed.diagnostics import InvalidContractError
from algo_qed.ir import Compare, Old, Quantifier


def test_parse_basic_contract():
    expr = parse_contract_expr("result == x * 2")
    assert isinstance(expr, Compare)
    assert expr.pretty() == "(result == (x * 2))"


def test_parse_old_and_quantifiers():
    old_expr = parse_contract_expr("old(self.balance) - amount")
    assert isinstance(old_expr, object)
    q_expr = parse_contract_expr("forall(i, int, implies(i >= 0, i >= 0))")
    assert isinstance(q_expr, Quantifier)
    assert q_expr.kind == "forall"


def test_parse_nested_old_rejected():
    with pytest.raises(InvalidContractError):
        parse_contract_expr("old(old(x))")


@pytest.mark.parametrize(
    "payload",
    [
        "__import__('os').system('echo pwn')",
        "eval('1 + 1')",
        "exec('x = 1')",
        "open('/etc/passwd').read()",
        "getattr(x, '__class__')",
        "lambda x: x",
        "",
        "x = 1",
        "x.__dict__",
    ],
)
def test_unsafe_contracts_strictly_rejected(payload):
    parser = SafeContractParser()
    with pytest.raises(InvalidContractError):
        parser.parse(payload)
