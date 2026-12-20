# ALGO(qed) ∎

![CI](https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml/badge.svg)

**Quod Erat Demonstrandum** — *Beyond testing. Towards proof.*

ALGO(qed) is a deterministic, AI-independent formal software verification engine backed by Z3.
It verifies implementations against explicit behavioural contracts without executing untrusted code during parsing or symbolic translation.

> **AI generates. Humans specify. ALGO(qed) verifies.**

## Quick Start

### Install

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e .
uv pip install --python .venv/bin/python pytest
```

### Python API

```python
from algo_qed import requires, ensures, verify

@requires("x >= 0")
@ensures("result == x * 2")
def double(x: int) -> int:
    return x * 2

report = verify(double)
print(report)
```

Output:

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

### Combined Contract Decorator

```python
from algo_qed import contract, verify

@contract(
    requires=["x >= 0"],
    ensures=["result == x * 2"],
)
def double(x: int) -> int:
    return x * 2

report = verify(double)
```

### Counterexample Detection

```python
@requires("x >= 0")
@ensures("result == x * 2")
def double_buggy(x: int) -> int:
    return x * 3
```

```text
ALGO(qed)
────────────────────────────────
Function: double_buggy

Status: DISPROVEN

Violated contract:
    result == x * 2

Counterexample:
    x = 1
Actual result:   3

Reproduction:    CONFIRMED

Location:
    examples/double.py:21
```

## CLI Usage

```bash
algo-qed verify examples/double.py
algo-qed verify examples/double.py --function double
algo-qed verify examples/double.py --solver z3 --timeout 10000
algo-qed verify examples/double.py --format json --export-smtlib -o report.json
algo-qed verify examples/
algo-qed explain report.json
algo-qed replay counterexample.json
algo-qed capabilities
```

### Exit Codes

| Exit Code | Status |
|---|---|
| `0` | `VERIFIED` or `BOUNDED_VERIFIED` |
| `1` | `DISPROVEN` |
| `2` | `INVALID_CONTRACT` |
| `3` | `INCONCLUSIVE` |
| `4` | `UNSUPPORTED` |
| `5` | `ERROR` |

## Documentation

- [Architecture](docs/architecture.md)
- [Semantic Specification](docs/semantics.md)
- [Security & Trusted Computing Base](docs/security_and_tcb.md)
- [Capability & Limitation Matrix](docs/capability_matrix.md)
- [Changelog](CHANGELOG.md)

## Running Tests & Benchmarks

```bash
.venv/bin/pytest
.venv/bin/python benchmarks/bench_suite.py
```

## License

MIT License. See [LICENSE](LICENSE).
