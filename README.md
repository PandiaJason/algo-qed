# ALGO(qed) ∎

![CI](https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)

**Quod Erat Demonstrandum** — *Beyond testing. Towards proof.*

ALGO(qed) is an open-source, deterministic, AI-independent formal verification engine backed by **Z3** for **Python, Go, and C++** — no new programming language required.

> **AI generates. Humans specify. ALGO(qed) verifies.**

---

## Why ALGO(qed)?

Unit tests check a handful of inputs. ALGO(qed) checks **all possible inputs** mathematically — and shows you the exact counterexample when a bug exists:

- **Python**: Catches negative `//` & `%` misconceptions, out-of-bounds/negative indexing, division by zero, frame violations (`@modifies`), broken loop invariants, non-terminating recursion, and (opt-in) IEEE 754 `0.1 + 0.2 != 0.3` rounding bugs.
- **Go**: Uses Go's real `go/parser` + fixed-width bit-vectors. Respects Go's defined two's-complement signed wraparound by default (`--overflow-mode auto`), or catches overflow proactively with `--overflow-mode strict` (e.g., `x = 1073741824` for `int32 x * 2`).
- **C++**: Uses Clang's JSON AST (`-Xclang -ast-dump=json`). Treats signed overflow, `-INT32_MIN`, `INT32_MIN / -1`, and `INT32_MIN % -1` as **mandatory Undefined Behaviour failures**.
- **Minimal 64-bit Machine-Code Validator**: Compiles a restricted pure-integer subset to a modeled 64-bit register ISA and proves equivalence (`EQUIVALENT`) or catches miscompilations (`DIVERGENT`) via Z3.
- **Zero-Dependency MCP Server**: `algo-qed mcp` lets AI coding agents call Z3 deterministically over stdio — **AI never decides the verification status**.

---

## Quick Start

```bash
git clone https://github.com/PandiaJason/algo-qed.git
cd algo-qed
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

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

### 6 Functions That Pass Unit Tests — Broken Mathematically

```bash
python examples/ai_bugs_tests_miss.py
```

```text
Happy-path unit tests: 7/7 PASSED ✓
Now asking ALGO(qed) to prove all 6 functions for ALL inputs...

  cache_insert     -> DISPROVEN  counterexample={'size': 1, 'capacity': 1}
  cd_parent        -> DISPROVEN  counterexample={'depth': 0}
  avg_floor        -> DISPROVEN  counterexample={'total': 0, 'count': 0}
  clamp_typo       -> DISPROVEN  counterexample={'x': -1, 'lo': 0, 'hi': 0}
  rare_backdoor    -> DISPROVEN  counterexample={'x': 987654321012345}
  first_char       -> DISPROVEN  counterexample={'s': ''}
```

### Bugs Tests Often Miss

```bash
# C++ Undefined Behaviour: INT32_MIN / -1, -INT32_MIN, signed overflow
algo-qed verify examples/cpp_math.cpp

# Go fixed-width wraparound (auto) vs overflow-prevention (strict)
algo-qed verify examples/go_math.go --overflow-mode strict

# IEEE 754 Float64 rounding (0.1 + 0.2 != 0.3)
algo-qed verify examples/double.py --float-mode ieee754 --check-proofs

# Minimal 64-bit machine-code translation validation
algo-qed validate-asm examples/double.py --function double

# Stdio MCP server for AI agents
algo-qed mcp
```

### GitHub Action

```yaml
- uses: PandiaJason/algo-qed@main
  with:
    target: examples/double.py
```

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

---

## Security & Honest Limitations

- **Zero `eval()` / `exec()`** in contract parsing — strict AST allowlist only.
- **No untrusted code execution** during parsing or symbolic translation.
- Counterexample replay runs in an isolated subprocess (`python -I -S`) with timeouts and restricted builtins.
- **Not yet full production TCB**: proof DAG checking currently reports un-reproved Z3 rules explicitly in `trusted_rules`; Go/C++ cover documented subsets; unannotated loops return `BOUNDED_VERIFIED` (never `VERIFIED`). See [capability_matrix.md](docs/capability_matrix.md) and [security_and_tcb.md](docs/security_and_tcb.md).

## Documentation

- [Architecture](docs/architecture.md)
- [Semantic Specification](docs/semantics.md)
- [Security & Trusted Computing Base](docs/security_and_tcb.md)
- [Capability & Limitation Matrix](docs/capability_matrix.md)
- [Changelog](CHANGELOG.md)

## Running Tests & Benchmarks

```bash
pytest -v
python benchmarks/bench_suite.py
```

## License

MIT License. See [LICENSE](LICENSE).
