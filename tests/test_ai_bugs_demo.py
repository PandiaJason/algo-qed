"""Regression test for the examples/ai_bugs_tests_miss.py showcase demo."""

import importlib.util
from pathlib import Path

from algo_qed import VerificationStatus, verify_file


def test_ai_bugs_demo_passes_naive_tests_and_all_disproven():
    demo_path = Path(__file__).resolve().parent.parent / "examples" / "ai_bugs_tests_miss.py"
    spec = importlib.util.spec_from_file_location("ai_bugs_tests_miss", demo_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # Naive unit tests pass
    mod.run_happy_path_tests()

    # ALGO(qed) disproves all 6 buggy functions with exact counterexamples
    reports = verify_file(demo_path)
    assert len(reports) == 6
    for rep in reports:
        assert rep.status == VerificationStatus.DISPROVEN, f"{rep.function_name}: {rep.status}"
        assert rep.counterexamples
