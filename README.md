<h1 align="center">ALGO(qed) ∎</h1>
<p align="center"><i>Quod Erat Demonstrandum — Beyond testing. Towards proof.</i></p>

<p align="center">
  <a href="https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml"><img src="https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <a href="https://pypi.org/project/algo-qed/"><img src="https://img.shields.io/pypi/v/algo-qed.svg" alt="PyPI"/></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue.svg" alt="Python"/>
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License"/>
  <img src="https://img.shields.io/badge/backend-Z3%20SMT-3fb950.svg" alt="Z3 SMT"/>
  <img src="https://img.shields.io/badge/status-experimental-orange.svg" alt="Status"/>
</p>

<p align="center"><b>Stop hoping unit tests caught the edge case. Formally verify Python, Go, and C++ with Z3 — without rewriting your codebase in a new language.</b></p>

<p align="center"><b>AI generates. Humans specify. ALGO(qed) verifies.</b></p>

---

## 6 Functions That Pass Unit Tests — Broken Mathematically

Every function below passes happy-path unit tests cleanly. **ALGO(qed)** checks *all possible inputs* with Z3 and breaks all 6 in under a second:

<p align="center">
  <img src="docs/demo.svg?v=4" alt="ALGO(qed) Terminal Demo" width="100%"/>
</p>

```bash
pip install algo-qed
python examples/ai_bugs_tests_miss.py
```

No fuzzing. No guessing. No LLM in the verification loop.

---

## Architecture

<p align="center">
  <img src="docs/architecture.svg?v=4" alt="ALGO(qed) Verification Pipeline" width="100%"/>
</p>

ALGO(qed) is **deterministic and AI-independent**. For every function with precondition `P`, implementation semantics `I`, and postcondition `Q`, it checks satisfiability of `P ∧ I ∧ ¬Q` via **Z3**:

- **`UNSAT`** → **`VERIFIED ∎`** (no counterexample exists within the encoded semantics and assumptions)
- **`SAT`** → **`DISPROVEN`** (concrete counterexample extracted and replayed in an isolated subprocess)
- **`UNKNOWN`** → **`INCONCLUSIVE`** (solver uncertainty is always preserved, never turned into a pass)
- **Contradictory `P`** → **`INVALID_CONTRACT`** (vacuous verification is blocked)

---

## Quick Start

### Python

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

### C++ (Undefined Behaviour via Clang JSON AST)

```bash
algo-qed verify examples/cpp_math.cpp
```

Catches **signed 32-bit overflow UB**, **`-INT32_MIN`**, **`INT32_MIN / -1`**, and **`INT32_MIN % -1`**:

```text
Function: double_overflow_ub
Status: DISPROVEN
Violated contract: Integer overflow (signed) in (x * 2)
Counterexample:    x = 1073741824
```

### Go (Language-Accurate Wraparound vs Strict Overflow Check)

```bash
# Default: respects Go's defined two's-complement signed wraparound
algo-qed verify examples/go_math.go

# Opt-in: enforce strict overflow-free guarantees on signed and unsigned ints
algo-qed verify examples/go_math.go --overflow-mode strict
```

### IEEE 754 `Float64`, Proof DAGs, Machine-Code Validator & MCP Server

```bash
# Catches 0.1 + 0.2 != 0.3 rounding discrepancy under bit-precise Float64
algo-qed verify examples/double.py --float-mode ieee754 --check-proofs

# Compiles a pure-integer subset to a modeled 64-bit ISA and proves equivalence
algo-qed validate-asm examples/double.py --function double

# Zero-dependency stdio MCP server so AI coding agents verify with Z3 deterministically
algo-qed mcp
```

### GitHub Action

```yaml
- uses: PandiaJason/algo-qed@main
  with:
    target: examples/double.py
    overflow-mode: auto   # auto (C++=ub, Go=wrap) | ub | wrap | strict
    float-mode: real      # real | ieee754
```

---

## Project Status (Honest Maturity Table)

ALGO(qed) is pre-1.0. We never hide unsupported constructs or un-reproved solver rules.

| Subsystem | Status | Notes |
|---|---|---|
| Python frontend (`ast`) | **Implemented** | Int, bool, str, sequences, branches, calls, loops, exceptions, `old`, `modifies`, quantifiers |
| Exact Python semantics | **Implemented** | Floor div `//`, divisor-signed `%`, negative indexing, short-circuit `and`/`or` guards |
| Go frontend (`go/parser`) | **Implemented (subset)** | Fixed-width signed/unsigned bit-vectors; defined wraparound (`auto`) or `strict` overflow check |
| C++ frontend (Clang JSON AST) | **Implemented (subset)** | Fixed-width signed/unsigned bit-vectors; signed overflow, `-INT_MIN`, `INT_MIN / -1` = UB |
| IEEE 754 `Float64` mode | **Implemented (opt-in)** | `--float-mode ieee754` via Z3 `FloatingPoint` (`RNE` rounding) |
| Inductive loops & `@decreases` | **Implemented** | Unannotated loops return **`BOUNDED_VERIFIED`** (never `VERIFIED`) |
| Counterexample replay | **Implemented** | Isolated `python -I -S` subprocess with timeouts & restricted builtins |
| Proof DAG structural checker | **Partial** | Checks `asserted`, `mp`, `trans`, `symm`, root `false`; explicitly lists `trusted_rules` |
| Machine-code validator | **Restricted subset** | 64-bit register ISA (`MOV/ADD/SUB/IMUL/NEG/CMP/J*/RET`); not full x86-64/ARM64 ABI |
| Stdio MCP server | **Implemented** | Zero external deps; exposes `verify_source`, `verify_file`, `validate_asm` |
| cvc5 cross-solver backend | **Planned** | Explicitly raises `BackendUnavailableError` |
| Complex heap aliasing | **Unsupported** | Explicitly emits `UNSUPPORTED` |

See [capability_matrix.md](docs/capability_matrix.md) and [security_and_tcb.md](docs/security_and_tcb.md) for the full Trusted Computing Base.

---

## Honest Comparison

| Feature | **ALGO(qed)** | Dafny / Verus | CrossHair | Rattle |
|---|---|---|---|---|
| **Requires a new language?** | **No** (Python, Go, C++ subsets) | Yes | No (Python) | Yes (Rust-like) |
| **Mathematical backend** | Z3 SMT | Z3 | Z3 | AnTT (Cubical TT) |
| **C++ UB vs Go wraparound** | **Explicit (`--overflow-mode`)** | N/A | N/A | N/A |
| **IEEE 754 float mode** | Opt-in (`Float64`) | Partial | Limited | — |
| **Proof certificate checker** | Partial DAG checker (lists trusted rules) | Z3 / Boogie | No | Full `antt` kernel |
| **Machine-code verification** | Restricted 64-bit validator | No | No | Verified x86-64 backend |
| **AI-agent MCP server** | **Built-in (`algo-qed mcp`)** | No | No | Agent-oriented |

---

## Exit Codes (CI/CD)

| Exit Code | Status |
|---|---|
| `0` | `VERIFIED` or `BOUNDED_VERIFIED` |
| `1` | `DISPROVEN` |
| `2` | `INVALID_CONTRACT` |
| `3` | `INCONCLUSIVE` |
| `4` | `UNSUPPORTED` |
| `5` | `ERROR` |

## Security

- **Zero `eval()` / `exec()`** in contract parsing — strict AST allowlist only.
- **No untrusted code execution** during parsing or symbolic translation.
- All submitted source files and specs are treated as untrusted input with configurable path, loop-unroll, recursion-depth, memory, and solver-time limits.

## Documentation

- [Architecture](docs/architecture.md)
- [Semantic Specification](docs/semantics.md)
- [Security & Trusted Computing Base](docs/security_and_tcb.md)
- [Capability & Limitation Matrix](docs/capability_matrix.md)
- [Changelog](CHANGELOG.md)

## Roadmap

- [x] Python AST frontend, exact `//`/`%` semantics, inductive loops, `@decreases`, `old`, `@modifies`, quantifiers
- [x] Go frontend (`go/parser`) with language-accurate signed wraparound (`auto`) vs `strict` overflow mode
- [x] C++ frontend (Clang JSON AST) catching signed overflow, `-INT_MIN`, `INT_MIN / -1`, and `INT_MIN % -1` UB
- [x] Opt-in IEEE 754 `Float64` mode, proof DAG structural checker, minimal 64-bit ASM translation validator
- [x] Zero-dependency stdio MCP server (`algo-qed mcp`), GitHub Action (`action.yml`), PyPI `0.1.0`
- [ ] cvc5 dual-solver cross-checking
- [ ] Deeper proof-kernel checking (shrinking `trusted_rules`)
- [ ] Go slices/loops & C++ pointers/arrays
- [ ] Expanded differential fuzzing & mutation testing

## Related Projects

Part of the same engineering push for faster, safer systems software:

- **[OwnedC](https://github.com/PandiaJason/OwnedC)** — Ownership verification, RAII, and memory safety diagnostics for standard C without rewriting your codebase.
- **[qi-sort](https://github.com/PandiaJason/qi-sort)** — Microarchitecture-aware L1-bound radix sorting family for modern CPUs.

## Contributing & License

Issues, **soundness bug reports** (especially any case where ALGO(qed) wrongly reports `VERIFIED`), and PRs are very welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

```bash
git clone https://github.com/PandiaJason/algo-qed.git
cd algo-qed
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

Licensed under the [MIT License](LICENSE).

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=PandiaJason/algo-qed&type=Date)](https://star-history.com/#PandiaJason/algo-qed&Date)

<p align="center"><b>If ALGO(qed) caught a bug your tests missed, consider giving it a star ⭐</b></p>

<p align="center"><b>ALGO(qed) — Beyond testing. Towards proof. ∎</b></p>
