# ALGO(qed)

[![CI](https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml/badge.svg)](https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/algo-qed.svg)](https://pypi.org/project/algo-qed/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Formal verification for Python, Go, and C++ backed by Z3.**
When you read code, you trace each branch in your head and ask *"Wait — what if `balance = 0` and `amount = 1`?"* **ALGO(qed)** automates that exact mental proof — it never gets tired, never skips a branch, and never misses edge cases like `987654321012345` or `-2147483648 / -1`.

No new programming language. No LLM deciding the verdict.

> **AI generates. Humans specify. ALGO(qed) verifies.**

---

## The Problem

**Passing tests does not mean your code has no bugs.**

Tests only check the handful of examples you remembered to write — they can never try every possible number, string, or edge case. Meanwhile, AI writes code faster than anyone can read line by line, so small mistakes slip straight into real apps.

**ALGO(qed)** fixes this by checking *every possible input* with math instead of guessing a few examples.

## Step-by-Step Example: Manual vs AI vs ALGO(qed)

A wallet withdrawal function should never return a negative balance.

### Step 1 — Manual Code (happy-path tests only)

A human writes the function and tests two normal cases (`amount <= balance`).

```python
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance

assert withdraw(100, 30) == 70
assert withdraw(50, 50) == 0
print("withdraw(100, 30) =", withdraw(100, 30))
print("withdraw(50, 50)  =", withdraw(50, 50))
print("Manual tests PASSED!")
```

**Output:**

```text
withdraw(100, 30) = 70
withdraw(50, 50)  = 0
Manual tests PASSED!
```

### Step 2 — Buggy AI Code (same tests still pass!)

An AI writes a plausible version that accidentally returns `balance - 1` when `amount > balance`. Both unit tests still pass because they never enter that branch — the bug only appears if someone happens to test `withdraw(0, 1)`.

```python
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance - 1  # bug: still subtracts 1 when amount > balance

assert withdraw(100, 30) == 70
assert withdraw(50, 50) == 0
print("withdraw(100, 30) =", withdraw(100, 30))
print("withdraw(50, 50)  =", withdraw(50, 50))
print("AI tests PASSED!")
```

**Output:**

```text
withdraw(100, 30) = 70
withdraw(50, 50)  = 0
AI tests PASSED!
```

### Step 3 — ALGO(qed) Catches the Bug Automatically

Add the rules once (`@requires` for allowed inputs, `@ensures` for guaranteed output). Even with the same passing unit tests, **ALGO(qed)** checks *every branch* mathematically and finds `balance = 0, amount = 1 -> -1` on its own.

```python
from algo_qed import requires, ensures, verify

@requires("balance >= 0")
@requires("amount >= 0")
@ensures("result >= 0")
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance - 1  # bug

assert withdraw(100, 30) == 70
assert withdraw(50, 50) == 0
print(verify(withdraw))
```

**Output:**

```text
ALGO(qed)
────────────────────────────────
Function: withdraw

Status: DISPROVEN

Violated contract:
    result >= 0

Counterexample:
    balance = 0
    amount = 1
Actual result:   -1

Reproduction:    CONFIRMED
```

### Step 4 — Fix the Bug & Prove It for All Inputs

Change `return balance - 1` to `return balance`. Now **ALGO(qed)** proves both rules hold for *every* non-negative `balance` and `amount` (not just `100, 30` and `50, 50`).

```python
from algo_qed import requires, ensures, verify, VerificationStatus

@requires("balance >= 0")
@requires("amount >= 0")
@ensures("result >= 0")
@ensures("result == balance - amount if amount <= balance else result == balance")
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance  # fixed

report = verify(withdraw)
assert report.status == VerificationStatus.VERIFIED
print(report)
```

**Output:**

```text
ALGO(qed)
────────────────────────────────
Function: withdraw

Precondition satisfiability  PASS
Postcondition                PROVEN
Runtime safety               PROVEN
Termination                  PROVEN

Overall status: VERIFIED ∎
```

### Bonus — Zero-Import Mode (no `import algo_qed` needed)

You can also verify plain files from the CLI without importing `algo_qed` at all. It reads the code statically and never runs it:

```python
# legacy.py (no import algo_qed!)
def split_bill(total: int, people: int) -> int:
    return total // people
```

```bash
algo-qed verify legacy.py --function split_bill
```

**Output:**

```text
ALGO(qed)
────────────────────────────────
Function: split_bill

Status: DISPROVEN

Violated contract:
    people != 0 (division by zero)

Counterexample:
    total = 0
    people = 0
Actual result:   'ZeroDivisionError: integer division or modulo by zero'

Reproduction:    CONFIRMED
```

Run the full walkthrough locally: `python examples/wallet_withdraw.py`

> **Why tests missed it:** The two unit tests only check the *happy path* (`amount <= balance`). They never enter the `amount > balance` branch, so a subtle `return balance - 1` bug ships with green CI. **ALGO(qed)** checks every branch mathematically and finds `balance = 0, amount = 1 → -1`.

---

## Usage Scenarios (With or Without Importing)

ALGO(qed) reads source files statically (`ast.parse`, `go/parser`, Clang JSON AST) — **the file you verify never has to import or run `algo_qed`.**

| Scenario | Import needed? | Contracts needed? | What ALGO(qed) checks | Command |
|---|---|---|---|---|
| **Plain Python** | No | No | Div/mod by zero, bounds errors, unexpected exceptions, termination | `algo-qed verify legacy.py --function name` |
| **Python comment rules** | Never | `# @requires` / `# @ensures` | Full contract proof + safety (zero runtime dependency!) | `algo-qed verify wallet.py` |
| **Python API / `pytest`** | Yes | `@requires` / `@ensures` | Same proof inside your code or test suite (`verify(fn)`) | `pytest` |
| **Go / C++** | Never | `// @requires` / `// @ensures` | Contracts + overflow (Go wrap/`strict`, C++ UB) + div by zero | `algo-qed verify file.go` / `file.cpp` |
| **CI / AI Agents (MCP)** | No | Optional | Automated PR gating (`action.yml`) or deterministic tool calls | `algo-qed mcp` |

<sub>Comment contracts (`# @requires` in Python, `// @requires` in Go/C++) need zero imports and work cleanly with any existing runtime.</sub>

## Installation

```bash
pip install algo-qed
```

Optional toolchains for non-Python frontends:
- **Go**: `go` on `PATH` (uses stdlib `go/parser`)
- **C++**: `clang++` on `PATH` (uses `-Xclang -ast-dump=json`)

---

## More Languages & Commands

### Go

Uses Go's defined two's-complement wraparound for signed overflow by default (`--overflow-mode auto`), or checks for overflow proactively with `--overflow-mode strict`.

```go
// @requires x >= 0
// @requires x <= 1000
// @ensures result == x * 2
func DoubleSafe(x int32) int32 {
    return x * 2
}
```

```bash
algo-qed verify examples/go_math.go
algo-qed verify examples/go_math.go --overflow-mode strict
```

### C++

Treats signed overflow, `-INT32_MIN`, `INT32_MIN / -1`, and `INT32_MIN % -1` as mandatory **Undefined Behaviour** failures.

```cpp
// @requires a != -2147483648
// @requires b != 0
// @ensures result == a / b
int32_t div_safe(int32_t a, int32_t b) {
    return a / b;
}
```

```bash
algo-qed verify examples/cpp_math.cpp
```

### Other Built-In Commands

```bash
# Catch floating-point rounding bugs (e.g., 0.1 + 0.2 != 0.3) and check Z3 proof DAGs
algo-qed verify examples/double.py --float-mode ieee754 --check-proofs

# Prove a pure-integer function matches a minimal 64-bit register-machine lowering
algo-qed validate-asm examples/double.py --function double

# Export JSON report and SMT-LIB2 verification conditions
algo-qed verify examples/double.py --format json --export-smtlib -o report.json

# Run the 6-bug showcase demo where naive unit tests pass 7/7
python examples/ai_bugs_tests_miss.py
```

---

## Contract Cheat Sheet

| Contract | Meaning | Example |
|---|---|---|
| `@requires(expr)` | Allowed input condition | `@requires("x >= 0")` |
| `@ensures(expr)` | Guaranteed output condition | `@ensures("result == x * 2")` |
| `old(expr)` | Value before the function ran | `@ensures("self.balance == old(self.balance) - amount")` |
| `@invariant(expr)` | Property held at loop/class boundaries | `@invariant("0 <= i <= n")` |
| `@decreases(expr)` | Non-negative measure proving termination | `@decreases("n - i")` |
| `@modifies(*targets)` | Fields the function is allowed to change | `@modifies("self.balance")` |
| `@raises(*excs)` | Exceptions the function may raise | `@raises("ValueError")` |
| `qed_assert(expr)` | Inline proof obligation | `qed_assert("i == n")` |
| `forall` / `exists` | First-order quantifiers | `@ensures("forall(y, int, implies(y >= 0, result + y >= x))")` |

---

## Integration

### GitHub Action

```yaml
- uses: PandiaJason/algo-qed@main
  with:
    target: examples/double.py
    overflow-mode: auto   # auto (C++=ub, Go=wrap) | ub | wrap | strict
    float-mode: real      # real | ieee754
```

### MCP Server (for AI Coding Agents)

`algo-qed mcp` runs a zero-dependency JSON-RPC 2.0 server over stdio exposing `verify_source`, `verify_file`, and `validate_asm`. The AI can call Z3, but never decides the verdict.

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

---

## How It Works

<p align="center">
  <img src="docs/architecture.svg?v=4" alt="ALGO(qed) Verification Pipeline" width="100%"/>
</p>

1. **Static parsing** — reads source files and contracts without importing or running them (`eval()` and `exec()` are never used).
2. **Typed IR & semantics** — lowers Python, Go, or C++ into a shared IR while keeping language rules distinct (arbitrary-precision Python `int`, Go wraparound vs C++ UB).
3. **Verification conditions** — builds `P ∧ I ∧ ¬Q` obligations for contracts, division/bounds safety, loops, termination, and frame conditions.
4. **Z3 solving & replay** — rejects contradictory preconditions (`INVALID_CONTRACT`), replays Python counterexamples in an isolated `python -I -S` subprocess, and preserves `UNKNOWN` as `INCONCLUSIVE`.

### Step-by-Step Math on `withdraw`

1. **Check input rules are possible**: `balance >= 0 ∧ amount >= 0` is satisfiable (`balance = 0, amount = 0`) → **Precondition PASS**.
2. **Path A (`amount <= balance`)**: asks Z3 if `balance >= 0 ∧ amount >= 0 ∧ amount <= balance ∧ ¬(balance - amount >= 0)` has a solution → **`UNSAT`** (impossible → **PROVEN**).
3. **Path B (`amount > balance`)**: asks Z3 if `balance >= 0 ∧ amount >= 0 ∧ amount > balance ∧ ¬(balance - 1 >= 0)` has a solution → **`SAT`**: `balance = 0, amount = 1` gives `-1`.
4. **Sandbox replay**: runs `withdraw(0, 1)` in `python -I -S`, gets `-1` → **`DISPROVEN` (`CONFIRMED`)**.
5. Changing `return balance - 1` to `return balance` makes Path B **`UNSAT`** too → **`VERIFIED ∎`**.

---

## Empirical Benchmarks

All results below are reproducible directly from `benchmarks/` — see full methodology and tables in [docs/benchmarks.md](docs/benchmarks.md).

- **Before / After Bug-Fix Showcase (Python, Go, C++):** `5 / 5` `DISPROVEN` before the fix → **`5 / 5` `VERIFIED ∎`** after the fix with zero-import comment contracts (`benchmarks/before_after_fixes.py`).
- **Narrow-Constraint & Contract 3-Way Comparison:** `ALGO(qed)` caught **`10 / 10`** bugs (`10/10` replay-confirmed, **`5/5`** clean controls `VERIFIED ∎`, `40.65 ms` median) vs Random Fuzzing (`0 / 10`) vs Hypothesis (`2 / 10`, `187.87 ms` median) (`benchmarks/contract_comparison.py`).
- **Curated Edge-Case Suite:** `20 / 20` happy-path-passing buggy functions caught (`20/20` replay-confirmed), `10 / 10` controls `VERIFIED ∎` (`benchmarks/edge_case_suite.py`).
- **OpenAI HumanEval (`164` canonical solutions, zero contracts):** `9 VERIFIED`, `28 BOUNDED_VERIFIED`, `4 DISPROVEN`, `123 UNSUPPORTED`, **`0 ERROR`** (`benchmarks/humaneval_audit.py`).
- **CPython 3.12 stdlib (`113` functions, zero contracts):** `28 VERIFIED`, `14 DISPROVEN`, `71 UNSUPPORTED`, **`0 ERROR`** (`benchmarks/stdlib_audit.py`).

---

## Status & Limitations

ALGO(qed) is `v0.1.4` (experimental). Supported subsets and known limits are documented in [docs/capability_matrix.md](docs/capability_matrix.md) and [docs/security_and_tcb.md](docs/security_and_tcb.md).

| Component | Status | Scope |
|---|---|---|
| Python frontend | Implemented | Int, bool, str, sequences, branches, loops, invariants, `decreases`, `old`, `modifies`, quantifiers, exceptions |
| Go frontend | Subset | `go/parser`, signed/unsigned bit-vectors, `auto` (wrap) vs `strict` overflow |
| C++ frontend | Subset | Clang JSON AST, signed/unsigned bit-vectors, signed overflow / `-INT_MIN` / `INT_MIN / -1` UB |
| IEEE 754 `Float64` | Opt-in | `--float-mode ieee754` (`RNE` rounding) |
| Proof DAG checker | Partial | Checks `asserted`, `mp`, `trans`, `symm`, root `false`; lists un-reproved `trusted_rules` |
| Machine-code validator | Restricted | Modeled 64-bit register ISA (`MOV/ADD/SUB/IMUL/NEG/CMP/J*/RET`) |
| `cvc5` backend | Planned | Raises `BackendUnavailableError` |
| Complex heap aliasing | Unsupported | Explicitly returns `UNSUPPORTED` |

Unannotated loops are bounded and reported as `BOUNDED_VERIFIED` — never `VERIFIED`.

---

## Exit Codes

| Code | Status | Meaning |
|---:|---|---|
| `0` | `VERIFIED` / `BOUNDED_VERIFIED` | All checked obligations passed (bounded if loop limit applies) |
| `1` | `DISPROVEN` | A counterexample breaks a contract or safety check |
| `2` | `INVALID_CONTRACT` | Malformed, unsafe, or contradictory precondition |
| `3` | `INCONCLUSIVE` | Solver returned `UNKNOWN`, timed out, or hit a resource limit |
| `4` | `UNSUPPORTED` | Source uses an unmodeled feature |
| `5` | `ERROR` | Internal verification error |

---

## Documentation

- [Architecture](docs/architecture.md) — system layers and data flow
- [Semantic Specification](docs/semantics.md) — formal rules and soundness limits
- [Security & Trusted Computing Base](docs/security_and_tcb.md) — threat model, sandbox, and TCB
- [Capability Matrix](docs/capability_matrix.md) — implemented vs planned features
- [Empirical Benchmarks](docs/benchmarks.md) — HumanEval, HumanEvalPack vs Hypothesis, CPython stdlib, and before/after proof showcase
- [AGENTS.md](AGENTS.md) — drop-in instructions for AI coding agents (Claude Code, Cursor, Codex, Antigravity)
- [SKILL.md](SKILL.md) — reusable agent skill definition for integrating `algo-qed` via CLI or MCP
- [Changelog](CHANGELOG.md) — release history

## Development

```bash
git clone https://github.com/PandiaJason/algo-qed.git
cd algo-qed
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

Soundness bugs (any case where an incorrect program is reported as `VERIFIED`) are our **#1 priority** — please report them with the *Soundness Bug* issue template. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Inspiration

ALGO(qed) draws inspiration from the formal verification principles of [Rattle](https://github.com/anthropics/rattle), Dafny, Verus, and Gobra, while keeping its own architecture focused on verifying existing languages backed by Z3.

## License

[MIT](LICENSE)
