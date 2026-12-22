"""Differential tests verifying ALGO(qed)'s Z3 bit-vector semantics against
real compiled Go (`go run`) and C++ (`clang++`) binaries.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from algo_qed import VerificationStatus
from algo_qed.api.public import verify_cpp_source, verify_go_source


@pytest.mark.skipif(shutil.which("go") is None, reason="go toolchain not installed")
def test_differential_go_wraparound_matches_compiled_go():
    """Verify Z3 Go `auto` wraparound matches actual compiled Go execution."""
    go_code = '''package main

import "fmt"

// @ensures result == a + b
func WrapAdd(a int32, b int32) int32 {
	return a + b
}

func main() {
	// 2147483647 + 1 wraps to -2147483648 in Go spec
	fmt.Println(WrapAdd(2147483647, 1))
	fmt.Println(WrapAdd(-2147483648, -1))
}
'''
    with tempfile.NamedTemporaryFile(mode="w", suffix=".go", delete=True) as tmp:
        tmp.write(go_code)
        tmp.flush()
        proc = subprocess.run(["go", "run", tmp.name], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.strip().splitlines()
    assert lines == ["-2147483648", "2147483647"]

    # ALGO(qed) under Go `auto` semantics agrees: wraparound is defined, not UB
    auto_rep = verify_go_source(go_code, function="WrapAdd", overflow_mode="auto")[0]
    assert auto_rep.status == VerificationStatus.VERIFIED

    # ALGO(qed) under `strict` catches the exact wraparound overflow
    strict_rep = verify_go_source(go_code, function="WrapAdd", overflow_mode="strict")[0]
    assert strict_rep.status == VerificationStatus.DISPROVEN


@pytest.mark.skipif(
    shutil.which("clang++") is None, reason="clang++ toolchain not installed"
)
def test_differential_cpp_bitwise_and_safe_ops_match_compiled_cpp():
    """Verify Z3 C++ bit-vector semantics match real clang++ compiled output."""
    cpp_code = '''#include <cstdint>
#include <iostream>

// @requires b != 0
// @requires a != -2147483648
// @ensures result == (a & 255)
int32_t mask_low_byte(int32_t a, int32_t b) {
    return a & 255;
}

int main() {
    std::cout << mask_low_byte(300, 1) << "\\n";
    std::cout << mask_low_byte(-1, 1) << "\\n";
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as tmpdir:
        src = Path(tmpdir) / "t.cpp"
        exe = Path(tmpdir) / "t.out"
        src.write_text(cpp_code, encoding="utf-8")
        cproc = subprocess.run(
            ["clang++", "-std=c++17", str(src), "-o", str(exe)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert cproc.returncode == 0, cproc.stderr
        rproc = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
        assert rproc.returncode == 0
        assert rproc.stdout.strip().splitlines() == ["44", "255"]

    verify_src = '''#include <cstdint>

// @requires b != 0
// @requires a != -2147483648
// @ensures result == (a & 255)
int32_t mask_low_byte(int32_t a, int32_t b) {
    return a & 255;
}
'''
    rep = verify_cpp_source(verify_src, function="mask_low_byte")[0]
    assert rep.status == VerificationStatus.VERIFIED
