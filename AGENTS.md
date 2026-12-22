# AGENTS.md — Using ALGO(qed) With AI Coding Agents

This file defines how AI coding agents should use **ALGO(qed)** when writing, editing, or reviewing critical functions.

## Core Rule

**AI generates. Humans specify. ALGO(qed) verifies.**

- Never treat passing unit tests as a mathematical proof.
- Never modify, weaken, or delete a human-defined contract (`@requires`, `@ensures`, `# @requires`, `// @requires`) without explicit human approval.
- `VERIFIED` means only that the **specified obligations are proven under supported semantics** — never claim whole-program safety outside them.
- `BOUNDED_VERIFIED` must **never** be accepted or presented as full mathematical proof.
- Critical operations require **meaningful correctness contracts**, not just runtime safety checks.
- Never decide the verification status yourself — only report the verdict returned by `algo-qed` / Z3.

## How to Verify Code

### 1. CLI (zero imports required in target files)

```bash
pip install algo-qed

# Python (supports decorators OR zero-import `# @requires` / `# @ensures` comments)
algo-qed verify path/to/file.py

# Go (auto = Go signed wraparound, strict = overflow-free guarantee)
algo-qed verify path/to/file.go --overflow-mode auto

# C++ (signed overflow, -INT_MIN, INT_MIN / -1 treated as UB)
algo-qed verify path/to/file.cpp

# Plain function safety check (no contracts needed for div/mod by zero, bounds, exceptions)
algo-qed verify path/to/file.py --function func_name
```

### 2. MCP Server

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

Tools exposed:
- `verify_source` — verify Python, Go, or C++ source code string with optional `float_mode` (`real` | `ieee754`) and `export_smtlib`.
- `verify_file` — verify all contracted functions in a `.py`, `.go`, or `.cpp` file.
- `validate_asm` — compile a pure-integer Python function to the restricted 64-bit register ISA and prove equivalence via Z3.

## Acting on Verdicts

- `VERIFIED ∎` — all checked obligations proved within the modeled semantics.
- `BOUNDED_VERIFIED` — loop checked only up to bound; state this clearly (do not claim unbounded proof).
- `DISPROVEN` — inspect the counterexample, fix the implementation (not the spec), and re-verify.
- `INVALID_CONTRACT` — precondition is malformed, unsafe, or contradictory; ask the human to clarify the specification.
- `INCONCLUSIVE` / `UNSUPPORTED` — report transparently; never claim success.
