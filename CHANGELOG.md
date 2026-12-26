# Changelog

All notable changes to ALGO(qed) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.9] - 2026-12-27

### Fixed
- **Soundness:** Resolved all 4 side-effect & dict-semantics findings (21/21 cumulative audit findings fixed):
  - Rejected in-place `.append()` inside expressions (`ignored = a.append(x)`) as `UNSUPPORTED`.
  - Fixed omitted `dict.get(key)` default (no longer silently defaults to `0`; returns `PY_NONE_VAL` for empty/disjoint-key dicts and `UNSUPPORTED` otherwise).
  - Normalized Python `bool` dict keys to `int` (`True → 1`, `False → 0`) across `DictLit`, `Index`, `IndexAssignStmt`, `dict.get()`, and `in`/`not in`.
  - Rejected passing mutable containers (`list`/`dict`) to known functions without mutation summaries as `UNSUPPORTED`.
  - Set `state.raised = "__UNSUPPORTED__"` when `AssignStmt`, `FieldAssignStmt`, or `AugAssignStmt` catches `UnsupportedSyntaxError`, preventing partial states from leaking into postcondition checks.
- Added regression test `test_astra_expr_effects_dict_keys_and_call_mutation_fixed` in `tests/test_soundness_audit.py`.

## [0.1.8] - 2026-12-27

### Fixed
- **Soundness:** Resolved all 4 nested mutable container operations (17/17 cumulative audit findings fixed):
  - Added `_is_nested_mutable_seq(val)` to detect lists whose elements are mutable containers (`SeqSortRef` ≠ `StringSort`, or `ArraySortRef`).
  - Rejected storing mutable containers via `.append()`, list `box[i] = a`, dict `d[k] = a`, and nested in-place `box += [a]` as `UNSUPPORTED`.
  - Tainted free mutable variables and marked target unknown (`-1`) on nested mutable sequence concatenation (`box = [[1]] + [a]`).
- Added regression test `test_astra_nested_container_operations_unsupported` in `tests/test_soundness_audit.py`.

## [0.1.7] - 2026-12-27

### Fixed
- **Soundness:** Resolved the remaining 3 aliasing soundness issues (13/13 cumulative audit findings fixed):
  - Mutable parameter aliasing (`shared(a, a)`): functions with 2+ mutable parameters (`list`/`dict`) conservatively taint them as unknown (`-1`) so in-place mutations return `UNSUPPORTED`.
  - Nested mutable containers (`box = [a]`): allocating a container literal taints any mutable variables referenced inside it.
  - Self-rebinding (`a = a or [1]`): taints referenced mutable alias groups *before* overwriting `state.obj_ids[stmt.target] = -1`.
- Added regression test `test_astra_param_nested_and_self_rebind_aliasing_fixed` in `tests/test_soundness_audit.py`.

## [0.1.6] - 2026-12-27

### Fixed
- **Soundness:** Implemented bidirectional may-alias tainting (`_taint_alias_group` + `_taint_free_mutable_vars`) when assigning mutable containers from indirect/conditional expressions (`a if cond else [1]`, `a or [1]`, calls). Both the target and every mutable variable referenced in the RHS (plus their alias groups) are marked unknown (`-1`), so mutations through *either* side fail loudly as `UNSUPPORTED` instead of returning a false `VERIFIED`.
- Added regression test `test_astra_reverse_aliasing_soundness_fixed` covering `reverse_conditional`, `reverse_append`, `reverse_extend`, and transitive reverse aliasing.

## [0.1.5] - 2026-12-27

### Added
- Strict CI mode (`algo-qed verify --strict`): exits `3` on `BOUNDED_VERIFIED` and `2` when no contracted functions are found, so CI pipelines never pass without an unbounded `VERIFIED` proof.

### Fixed
- **Soundness:** Preserved exact Python operand values for short-circuit `and` / `or` (`BoolOp`) using `z3.If(py_to_bool(v), ...)` instead of coercing to boolean (raises `UNSUPPORTED` for incompatible operand sorts).
- **Soundness:** Modeled Python `None` and bare `return` using a disjoint singleton Z3 sort (`PY_NONE_SORT` / `PY_NONE_VAL`) instead of integer `0`, with `py_to_bool(None) == False` and disjoint-sort `is` / `is not` semantics.
- **Soundness:** Tracked mutable container aliasing via `SymbolicState.obj_ids`:
  - Direct `b = a` aliasing propagates mutations (`b[i] = x`, `b.append(x)`, `b[k] = v`, and in-place list `b += [x]`) to all aliases.
  - Indirect/conditional aliasing (`b = a if cond else [1]`, `b = a or [1]`, calls, etc.) marks identity unknown (`-1`) and fails loudly as `UNSUPPORTED` on any later in-place mutation instead of returning a false `VERIFIED`.
  - Fixed duplicated alias block inside `AugAssignStmt` that previously broke in-place list `+=` tracking.
- **CLI:** Forwarded `--float-mode`, `--overflow-mode`, and `--check-proofs` (`export_smtlib`) into `verify_directory()`.
- Added regression tests covering all 7 reported soundness cases (`test_astra_four_soundness_bugs_fixed`, `test_astra_aliasing_and_iadd_soundness_fixed`) and `--strict` / directory CLI options.

## [0.1.4] - 2026-12-22

### Added
- Python list comprehensions (`[expr for x in iter if cond]`, single synchronous generator) lowered soundly to `ForRangeStmt`.
- Python reduction builtins (`sum`, `all`, `any`) over generator expressions, list comprehensions, `range(...)`, and sequences.
- `for i, x in enumerate(seq[, start]):` loop lowering in the Python frontend.
- Pure nested helper `def` support via `FunctionIR.nested_functions` (closures capturing enclosing locals still explicitly report `UNSUPPORTED`).
- Homogeneous Python dictionaries (`_SymDict`) backed by Z3 value/presence arrays and exact size, modeling `DictLit`, `d[k]` (`KeyError` checks), `d[k] = v`, `d.get(k, default)`, `in`/`not in`, and `len(d)`.
- Reproducible benchmark harnesses:
  - `benchmarks/before_after_fixes.py` — 5/5 Python, Go, and C++ before/after bug-fix proofs.
  - `benchmarks/contract_comparison.py` — 3-way comparison vs Random Fuzzing and Hypothesis on narrow-constraint contract bugs.
  - `benchmarks/differential_comparison.py` — un-cherry-picked 3-way comparison on all 164 `bigcode/humanevalpack` problems.

### Fixed
- Guarded `_extract_comment_contracts` against out-of-range line indices when translating nested helper functions.
- Reduced HumanEval `UNSUPPORTED` count (`134 → 123`), raised `BOUNDED_VERIFIED` (`18 → 28`), and caught `HumanEval/4` (`mean_absolute_deviation` division by zero on `[]`) while keeping **`0` verifier errors** on both HumanEval (`0/164`) and CPython stdlib (`0/113`).
- Updated `README.md` version badge/prose (`v0.1.1 → v0.1.4`) and added an Empirical Benchmarks summary section.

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
