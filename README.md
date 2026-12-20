# ALGO(qed)

[![CI](https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml/badge.svg)](https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/algo-qed.svg)](https://pypi.org/project/algo-qed/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Deterministic formal verification for **Python**, **Go**, and **C++** backed by **Z3** — no new programming language, no LLM in the verdict path.

> AI generates. Humans specify. ALGO(qed) verifies.

## Why ALGO(qed)?

Unit tests only check the inputs you thought to test — boundary bugs (`count == 0`, `""`, `INT32_MIN / -1`, rare branches) pass CI and ship. Meanwhile, AI coding agents produce code faster than humans can manually review.

ALGO(qed) closes that gap: you declare short behavioural contracts (`@requires`, `@ensures`, invariants), and **Z3** checks **all possible inputs** deterministically — without adopting a new language.

<p align="center">
  <img src="docs/demo.svg?v=4" alt="ALGO(qed) catching 6 bugs that pass unit tests" width="100%"/>
</p>

## Installation

```bash
pip install algo-qed
```

Optional system toolchains for Go and C++ frontends: `go` (`go/parser`) and `clang++` (`-Xclang -ast-dump=json`).

## Quickstart

### Python API

```python
from algo_qed import requires, ensures, verify

@requires("x >= 0")
@ensures("result == x * 2")
def double(x: int) -> int:
    return x * 2

print(verify(double))
```

```text
ALGO(qed)
────────────────────────────────
Function: double

Precondition satisfiability  PASS
Postcondition                PROVEN
Runtime safety               PROVEN
Termination                  PROVEN

Overall status: VERIFIED ∎
```

### CLI

```bash
# Python
algo-qed verify examples/double.py
algo-qed verify examples/ai_bugs_tests_miss.py
algo-qed verify examples/double.py --float-mode ieee754 --check-proofs

# Go (auto = Go signed wraparound, strict = overflow-free guarantee)
algo-qed verify examples/go_math.go
algo-qed verify examples/go_math.go --overflow-mode strict

# C++ (signed overflow, -INT_MIN, INT_MIN / -1 treated as UB)
algo-qed verify examples/cpp_math.cpp

# Minimal 64-bit register-machine translation validation
algo-qed validate-asm examples/double.py --function double

# Machine-readable output and SMT-LIB2 export
algo-qed verify examples/double.py --format json --export-smtlib -o report.json
```

### Go & C++ Contract Syntax

```go
// @requires x >= 0
// @requires x <= 1000
// @ensures result == x * 2
func DoubleSafe(x int32) int32 {
    return x * 2
}
```

```cpp
// @requires a != -2147483648
// @requires b != 0
// @ensures result == a / b
int32_t div_safe(int32_t a, int32_t b) {
    return a / b;
}
```

### Contract Cheat Sheet

| Contract | Purpose | Example |
|---|---|---|
| `@requires(expr)` | Input precondition | `@requires("x >= 0")` |
| `@ensures(expr)` | Output postcondition | `@ensures("result == x * 2")` |
| `old(expr)` | Pre-state value in postcondition | `@ensures("self.balance == old(self.balance) - amount")` |
| `@invariant(expr)` | Class or loop boundary invariant | `@invariant("0 <= i <= n")` |
| `@decreases(expr)` | Well-founded termination measure | `@decreases("n - i")` |
| `@modifies(*targets)` | Allowed state mutations | `@modifies("self.balance")` |
| `@raises(*excs)` | Permitted exceptions | `@raises("ValueError")` |
| `qed_assert(expr)` | Inline proof obligation | `qed_assert("i == n")` |
| `forall` / `exists` | First-order quantifiers | `@ensures("forall(y, int, implies(y >= 0, result + y >= x))")` |

### Adopt Incrementally

1. Annotate **one** critical function (billing, quota, bounds, indexing, or arithmetic) and run `algo-qed verify path/to/file.py --function name`.
2. Add a check inside your existing test suite:
   ```python
   from algo_qed import VerificationStatus, verify_file
   assert verify_file("src/quota.py")[0].status == VerificationStatus.VERIFIED
   ```
3. Gate pull requests with the GitHub Action below (exits `1` on `DISPROVEN`).

### MCP Server

`algo-qed mcp` runs a zero-dependency JSON-RPC 2.0 server over stdio exposing `verify_source`, `verify_file`, and `validate_asm`.

```json
{
  "mcpServers": {
    "algo-qed": {
      "command": "algo-qed",
      "args": ["mcp"]
    }
  }
}
```

### GitHub Action

```yaml
- uses: PandiaJason/algo-qed@main
  with:
    target: examples/double.py
    overflow-mode: auto   # auto | ub | wrap | strict
    float-mode: real      # real | ieee754
```

## Architecture

<p align="center">
  <img src="docs/architecture.svg?v=4" alt="ALGO(qed) Verification Pipeline" width="100%"/>
</p>

All source files and contracts are parsed statically — **never imported, executed, or passed to `eval()`/`exec()`**. For each function with precondition `P`, implementation semantics `I`, and postcondition `Q`, ALGO(qed) checks satisfiability of `P ∧ I ∧ ¬Q` in Z3. Contradictory preconditions are rejected as `INVALID_CONTRACT` to prevent vacuous verification, and counterexamples for standalone Python functions are replayed in an isolated subprocess (`python -I -S`).

## Status & Limitations

ALGO(qed) is `v0.1.0` (experimental). Supported subsets and known limits are documented explicitly in [docs/capability_matrix.md](docs/capability_matrix.md) and [docs/security_and_tcb.md](docs/security_and_tcb.md).

| Component | Status | Scope |
|---|---|---|
| Python frontend | Implemented | Int, bool, str, sequences, branches, loops, invariants, `decreases`, `old`, `modifies`, quantifiers, exceptions |
| Go frontend | Subset | `go/parser`, fixed-width signed/unsigned bit-vectors, `auto` (wrap) vs `strict` overflow |
| C++ frontend | Subset | Clang JSON AST, fixed-width signed/unsigned bit-vectors, signed overflow / `-INT_MIN` / `INT_MIN / -1` UB |
| IEEE 754 `Float64` | Opt-in | `--float-mode ieee754` (`RNE` rounding) |
| Proof DAG checker | Partial | Verifies `asserted`, `mp`, `trans`, `symm`, root `false`; lists un-reproved `trusted_rules` |
| Machine-code validator | Restricted | Modeled 64-bit register ISA (`MOV/ADD/SUB/IMUL/NEG/CMP/J*/RET`) |
| `cvc5` backend | Planned | Raises `BackendUnavailableError` |
| Complex heap aliasing | Unsupported | Explicitly returns `UNSUPPORTED` |

Unannotated loops are bounded and reported as `BOUNDED_VERIFIED` — never `VERIFIED`.

## Exit Codes

| Code | Status | Meaning |
|---:|---|---|
| `0` | `VERIFIED` / `BOUNDED_VERIFIED` | All checked obligations passed (bounded if loop limit applies) |
| `1` | `DISPROVEN` | Counterexample violates a contract or safety obligation |
| `2` | `INVALID_CONTRACT` | Malformed, unsafe, or contradictory precondition |
| `3` | `INCONCLUSIVE` | Solver returned `UNKNOWN`, timed out, or hit a resource limit |
| `4` | `UNSUPPORTED` | Source construct is not implemented |
| `5` | `ERROR` | Internal verification error |

## Documentation

- [Architecture](docs/architecture.md)
- [Semantic Specification](docs/semantics.md)
- [Security & Trusted Computing Base](docs/security_and_tcb.md)
- [Capability Matrix](docs/capability_matrix.md)
- [Changelog](CHANGELOG.md)

## Development

```bash
git clone https://github.com/PandiaJason/algo-qed.git
cd algo-qed
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

Report soundness bugs (any case where an incorrect program is reported as `VERIFIED`) using the *Soundness Bug* issue template. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Inspiration

ALGO(qed) draws inspiration from the formal verification principles of [Rattle](https://github.com/anthropics/rattle), Dafny, Verus, and Gobra, while keeping its own architecture focused on verifying existing languages backed by Z3.

## License

[MIT](LICENSE)
