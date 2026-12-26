"""Tests for CLI, ALGO(n) VerificationGate, and explicit unsupported frontends/backends."""

import json
import pytest

from algo_qed.cli import main as cli_main
from algo_qed.diagnostics import BackendUnavailableError, UnsupportedSyntaxError
from algo_qed.frontends import CppFrontend, GoFrontend
from algo_qed.integrations import VerificationGate
from algo_qed.semantics import VerificationStatus
from algo_qed.solvers import get_solver_backend
from algo_qed.api import verify_source


def test_cli_verify_json_and_capabilities(capsys, tmp_path):
    target = tmp_path / "sample.py"
    target.write_text(
        '''
from algo_qed import requires, ensures

@requires("x >= 0")
@ensures("result == x * 2")
def double(x: int) -> int:
    return x * 2
''',
        encoding="utf-8",
    )
    rc = cli_main(["verify", str(target), "--format", "json", "--export-smtlib"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "VERIFIED"
    assert out["function"] == "double"
    assert "(check-sat)" in out["artifact"]["smtlib"]

    rc_caps = cli_main(["capabilities"])
    assert rc_caps == 0
    caps = json.loads(capsys.readouterr().out)
    assert "IMPLEMENTED" in caps["frontends"]["python"]
    assert "IMPLEMENTED" in caps["frontends"]["go"]
    assert "IMPLEMENTED" in caps["frontends"]["cpp"]


def test_cli_disproven_exit_code(tmp_path):
    target = tmp_path / "buggy.py"
    target.write_text(
        '''
@requires("x >= 0")
@ensures("result == x * 2")
def double_bad(x: int) -> int:
    return x * 3
''',
        encoding="utf-8",
    )
    rc = cli_main(["verify", str(target)])
    assert rc == VerificationStatus.DISPROVEN.exit_code


def test_unimplemented_frontends_and_backends_fail_explicitly():
    with pytest.raises(BackendUnavailableError):
        get_solver_backend("cvc5")


def test_algon_verification_gate_separates_tests_from_proof():
    bounded = verify_source(
        '''
@requires("n >= 0")
@ensures("result >= 0")
def loop_fn(n: int) -> int:
    i = 0
    while i < n:
        i = i + 1
    return i
'''
    )[0]
    gate = VerificationGate.evaluate(bounded, tests_passed=True)
    assert gate.tests_passed is True
    assert gate.bounded_only is True
    assert gate.formally_verified is False
    assert gate.ready_for_verified_badge is False


def test_cli_strict_mode_and_directory_options(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    (empty_dir / "plain.py").write_text("def helper(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
    assert cli_main(["verify", str(empty_dir)]) == 0
    assert cli_main(["verify", str(empty_dir), "--strict"]) == 2

    bounded_file = tmp_path / "bounded.py"
    bounded_file.write_text(
        '''
# @requires n >= 0
# @ensures result >= 0
def loop_fn(n: int) -> int:
    i = 0
    while i < n:
        i = i + 1
    return i
''',
        encoding="utf-8",
    )
    assert cli_main(["verify", str(bounded_file)]) == 0
    assert cli_main(["verify", str(bounded_file), "--strict"]) == 3

    verified_dir = tmp_path / "verified"
    verified_dir.mkdir()
    (verified_dir / "ok.py").write_text(
        '''
# @requires 0 <= x <= 1
# @ensures result >= 0
def add_one(x: float) -> float:
    return x + 1
''',
        encoding="utf-8",
    )
    assert cli_main(["verify", str(verified_dir), "--strict", "--float-mode", "ieee754", "--overflow-mode", "strict"]) == 0
