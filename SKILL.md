---
name: algo-qed
description: Use ALGO(qed) for formal verification of Python, Go, and C++ code with Z3-backed contracts. Trigger when writing or reviewing critical functions, adding requires/ensures, checking for overflows or division-by-zero, verifying AI-generated code, or when the user mentions algo-qed, formal verification, contracts, or mathematical proof of code properties.
---

# ALGO(qed) — Formal Verification Skill

Use this skill whenever code correctness beyond unit tests matters. **ALGO(qed)** proves (or disproves) contracts mathematically via Z3 instead of sampling a few inputs.

## Core Principle

**AI generates. Humans specify. ALGO(qed) verifies.**

- Never treat green unit tests as proof.
- Never weaken, modify, or delete a human-written contract without explicit human approval.
- Never invent a verification status. Only report the exact verdict returned by `algo-qed` / Z3.
- `VERIFIED` means **the specified obligations are proven under supported semantics** — not that the entire program is globally safe outside those obligations.
- `BOUNDED_VERIFIED` must **never** be accepted or presented as a full mathematical proof.
- For critical operations (money, quotas, permissions, buffer/offset math), require **meaningful correctness contracts** — not just runtime safety checks.

## When to Apply

- Critical numeric, financial, safety, or security logic
- Functions handling money, balances, counters, indexes, or fixed-width integers
- AI-generated or heavily refactored code that "looks correct"
- Any code where a single edge-case bug is expensive
- Before merging changes that touch overflow-prone arithmetic, bounds, or division

Prefer zero-import style (`# @requires` in Python, `// @requires` in Go/C++) so the target code stays free of runtime dependencies.

## Installation & Invocation

```bash
pip install algo-qed
```

### CLI (preferred for agents)

```bash
# Python — contracts via decorators or zero-import comments
algo-qed verify path/to/file.py
algo-qed verify path/to/file.py --function name

# Go (auto = Go signed wraparound, strict = overflow-free guarantee)
algo-qed verify path/to/file.go --overflow-mode auto
algo-qed verify path/to/file.go --overflow-mode strict

# C++ (signed overflow, -INT_MIN, INT_MIN / -1, INT_MIN % -1 treated as UB)
algo-qed verify path/to/file.cpp

# IEEE 754 Float64 rounding check + Z3 proof DAG check
algo-qed verify path/to/file.py --float-mode ieee754 --check-proofs

# Machine-readable JSON report + SMT-LIB2 export
algo-qed verify path/to/file.py --format json --export-smtlib -o report.json

# Minimal 64-bit register-machine translation validation
algo-qed validate-asm path/to/file.py --function name
```

### MCP Server (for agent tool calling)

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

Exposed tools: `verify_source`, `verify_file`, `validate_asm`.

## Writing Contracts

| Annotation | Purpose | Example |
|---|---|---|
| `@requires` / `# @requires` | Input condition | `balance >= 0` |
| `@ensures` / `# @ensures` | Output guarantee | `result >= 0` |
| `old(expr)` | Pre-state value | `self.balance == old(self.balance) - amount` |
| `@invariant` | Loop / class invariant | `0 <= i <= n` |
| `@decreases` | Termination measure | `n - i` |
| `@modifies` | Allowed side effects | `@modifies("self.balance")` |
| `@raises` | Allowed exceptions | `@raises("ValueError")` |
| `forall` / `exists` | Quantifiers | `forall(y, int, implies(y >= 0, result + y >= x))` |

Place comment-style contracts immediately above the function:

```python
# @requires balance >= 0
# @requires amount >= 0
# @ensures result >= 0
# @ensures result == balance - amount if amount <= balance else result == balance
def withdraw(balance: int, amount: int) -> int:
    if amount <= balance:
        return balance - amount
    return balance
```

The same pattern works in Go and C++ with `// @requires` / `// @ensures`.

## Interpreting Verdicts

| Exit | Status | Meaning | Agent Action |
|---:|---|---|---|
| `0` | `VERIFIED ∎` | Specified obligations proved under supported semantics | Report verified for the stated contracts & modeled subset only (not whole-program safety). |
| `0` | `BOUNDED_VERIFIED` | Loops checked only up to bound | State the bound clearly. Never accept or present as full mathematical proof. |
| `1` | `DISPROVEN` | Counterexample found | Show the counterexample & reproduction status, fix the implementation (never the contract), re-verify. |
| `2` | `INVALID_CONTRACT` | Malformed, unsafe, or contradictory precondition | Ask the human to clarify the intended specification. |
| `3` | `INCONCLUSIVE` | Solver timeout / `UNKNOWN` | Report honestly. Do not claim success. |
| `4` | `UNSUPPORTED` | Language feature outside modeled subset | Report the unsupported construct. Do not claim verification. |
| `5` | `ERROR` | Internal verifier failure | Report the error and stop. |

Always surface the full counterexample and reproduction status when status is `DISPROVEN`.

## Language-Specific Notes

- **Python**: Arbitrary-precision integers (exact floor division `//` and divisor-signed modulo `%`). Supports strings, sequences, quantifiers, exceptions, `old`, `modifies`, `decreases`. Unsupported: arbitrary dicts/sets, comprehensions, `async`, generators, complex heap aliasing.
- **Go**: Uses real `go/parser`. Default `--overflow-mode auto` respects defined two's-complement wraparound; `--overflow-mode strict` demands overflow-free arithmetic.
- **C++**: Uses Clang JSON AST (`-Xclang -ast-dump=json`). Treats signed overflow, `-INT_MIN`, `INT_MIN / -1`, and `INT_MIN % -1` as mandatory Undefined Behaviour failures.

## Agent Workflow

1. Identify critical functions (money, indexes, fixed-width arithmetic, safety properties).
2. Propose or refine **meaningful correctness contracts** with the human (not just runtime safety checks). Prefer the strongest accurate contracts the human approves.
3. Add contracts as comments (zero-import) or decorators.
4. Run `algo-qed verify`.
5. On `DISPROVEN`: present the exact counterexample, fix the code, re-run.
6. On `INVALID_CONTRACT` or `UNSUPPORTED`: escalate to the human; do not modify or weaken the contract without explicit human approval.
7. Never claim "verified" unless the tool returned `VERIFIED` or clearly qualified `BOUNDED_VERIFIED`.

## Common Patterns

```python
# Non-negative result
# @requires x >= 0
# @ensures result >= 0

# Exact functional behaviour
# @ensures result == balance - amount if amount <= balance else result == balance

# Safe division
# @requires b != 0
# @ensures result == a // b

# Termination
# @decreases n - i

# Frame condition
# @modifies("self.balance")
# @ensures self.balance == old(self.balance) - amount
```

## Limitations (do not over-claim)

- Experimental (`v0.1.x`). See [docs/capability_matrix.md](docs/capability_matrix.md) for the current supported subset.
- Unannotated loops are only `BOUNDED_VERIFIED`.
- Complex mutable heap aliasing is unsupported.
- Bit-precise floating-point requires explicit `--float-mode ieee754`.
- Selective verification of critical functions is the goal — not whole-program verification.

## References

- Official agent guidance → [AGENTS.md](AGENTS.md)
- Capability & limitation matrix → [docs/capability_matrix.md](docs/capability_matrix.md)
- Semantic specification → [docs/semantics.md](docs/semantics.md)
- Security & Trusted Computing Base → [docs/security_and_tcb.md](docs/security_and_tcb.md)
