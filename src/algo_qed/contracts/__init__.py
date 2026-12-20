"""Contract specification system for ALGO(qed)."""

from algo_qed.contracts.ast import ContractClause, ContractSpec
from algo_qed.contracts.decorators import (
    CONTRACT_ATTR,
    contract,
    decreases,
    ensures,
    exists,
    forall,
    get_contract,
    implies,
    invariant,
    modifies,
    old,
    qed_assert,
    raises,
    requires,
)
from algo_qed.contracts.extractor import compile_contract_spec, extract_contract_spec
from algo_qed.contracts.parser import SafeContractParser, parse_contract_expr

__all__ = [
    "CONTRACT_ATTR",
    "ContractClause",
    "ContractSpec",
    "SafeContractParser",
    "compile_contract_spec",
    "contract",
    "decreases",
    "ensures",
    "exists",
    "extract_contract_spec",
    "forall",
    "get_contract",
    "implies",
    "invariant",
    "modifies",
    "old",
    "parse_contract_expr",
    "qed_assert",
    "raises",
    "requires",
]
