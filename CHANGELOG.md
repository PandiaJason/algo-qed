# Changelog

All notable changes to ALGO(qed) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.3] - 2026-12-22

### Added
- `for x in seq:` loop lowering to indexed `ForRangeStmt` in the Python frontend.
- Simultaneous tuple unpacking assignment (`a, b = b, a + b`) with exact temp-variable desugaring.
- Module-level constant resolution (`ONE_SIXTH = 1.0 / 6.0`, etc.) in the Python frontend.
- Fixed-width bitwise operators (`&`, `|`, `^`, `~`, `<<`, `>>`) for Go and C++ bit-vectors.
- Real differential tests against compiled Go (`go run`) and C++ (`clang++`) binaries.
- 200-case positive + 200-case mutated deterministic differential fuzzer.
- Reproducible benchmark harnesses: CPython 3.12 stdlib (`113` functions), official OpenAI HumanEval (`164` problems), and curated edge-case suite (`30` functions) documented in `docs/benchmarks.md`.

### Fixed
- Eliminated all internal verifier errors across both CPython 3.12 stdlib (**`0 / 113 ERROR`**) and OpenAI HumanEval (**`0 / 164 ERROR`**) via Z3 sort-mismatch guards and empty-list `.append()` element typing.
- Increased HumanEval handled problems from `22 → 30` (`+36%`) and doubled `BOUNDED_VERIFIED` (`9 → 18`).

## [0.1.2] - 2026-12-22

### Added
- `SKILL.md` agent skill with explicit soundness guardrails (`VERIFIED` scope, `BOUNDED_VERIFIED` rule, contract immutability, meaningful correctness contracts).

### Fixed
- Replaced non-existent `z3.fpIntToFP` with `z3.fpRealToFP(z3.RNE(), z3.ToReal(x), sort)` in `--float-mode ieee754` (caught by testing against CPython 3.12's `colorsys._v`).
- Unresolved module globals inside function bodies now report `UNSUPPORTED` explicitly instead of silently becoming unconstrained free symbolic variables.
- `ReturnStmt` exceptions now mark `state.raised = "__UNSUPPORTED__"` so partial exit states cannot trigger bogus `DISPROVEN` verdicts.

## [0.1.1] - 2026-12-20

### Added
- Zero-import Python comment contracts (`# @requires`, `# @ensures`, `# @invariant`, `# @decreases`, `# @modifies`, `# @raises`) matching Go and C++ syntax.
- Drop-in `AGENTS.md` for AI coding agents (Claude Code, Cursor, Codex, Antigravity).
- Clean light-theme ALGO-branded SVG architecture diagram (`docs/architecture.svg`) and semantic-colored terminal demo (`docs/demo.svg`).
- Runnable `examples/wallet_withdraw.py` Manual vs AI vs ALGO(qed) walkthrough and `examples/ai_bugs_tests_miss.py` showcase.
- Community health docs: `CONTRIBUTING.md`, `SECURITY.md`, and `.github/ISSUE_TEMPLATE/soundness_bug.yml`.
- Reusable GitHub Action (`action.yml`) and PyPI Trusted Publishing release workflow.

### Fixed
- Distinguished language-accurate overflow semantics (`--overflow-mode auto | ub | wrap | strict`): C++ signed overflow / `-INT_MIN` / `INT_MIN / -1` / `INT_MIN % -1` treated as UB; Go signed overflow respects defined two's-complement wraparound by default.

## [0.1.0] - 2026-12-20

### Added
- Core formal verification engine (`algo_qed`) backed by Z3.
- Safe, restricted contract specification parser (zero `eval()`/`exec()`):
  - `@requires`, `@ensures`, `@invariant`, `@decreases`, `@modifies`, `@raises`, `@contract`, `qed_assert`.
  - Contract expressions: `old(...)`, `forall(...)`, `exists(...)`, arithmetic, comparisons, boolean logic, `len(...)`, indexing, slicing, arithmetic helpers.
- Static AST-based contract extraction so untrusted Python source files are never imported or executed during parsing/verification.
- Universal typed intermediate representation (`algo_qed.ir`) preserving source locations and language-specific semantic distinctions.
- Python AST frontend translator supporting integers (arbitrary-precision), booleans, floats (real/IEEE 754 caveat documented), strings, lists, tuples, dicts, sets (subset), assignments, augmented assignments, branches, loops, assertions, function calls, recursion, simple classes/attributes, and exceptions.
- Explicit Python semantics helpers: floor division (`//`), Python modulo (`%`), negative indexing, division-by-zero safety, bounds checks, short-circuit boolean logic.
- Z3 SMT backend with SMT-LIB2 export, configurable timeouts, model extraction, and uncertainty preservation (`UNSAT`, `SAT`, `UNKNOWN`, `ERROR`).
- Path-sensitive symbolic execution engine supporting:
  - Precondition satisfiability (vacuity detection).
  - Postcondition verification (`P ∧ I ∧ ¬Q`).
  - Runtime safety obligations (division/modulo by zero, sequence bounds).
  - Inductive loop verification (invariant initialization, preservation, exit correctness, and well-founded termination via `@decreases`).
  - Bounded loop exploration explicitly reported as `BOUNDED_VERIFIED`.
  - Function contract composition at call sites.
  - Configurable path, loop-unroll, recursion-depth, and solver-time limits.
- Counterexample engine with isolated subprocess concrete replay and explicit confirmed vs abstract reporting.
- Machine-readable proof artifacts with SHA-256 source/specification hashes, solver version, verification conditions, and SMT-LIB2 export.
- Human-readable and JSON reporting formatters.
- `algo-qed` CLI supporting `verify`, `explain`, `replay`, `capabilities`, and `version`.
- ALGO(n) integration helper (`VerificationGate`).
- Real verification examples for ALGO(shell), ALGO(git), ALGO(cache), ALGO(queue), and ALGO(limiter).
- Comprehensive test suite and benchmark suite.
- Documentation covering architecture, semantics, security, trusted computing base (TCB), API, and capability matrix.
