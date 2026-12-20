# ALGO(qed) Architecture

ALGO(qed) maintains strict separation between:

1. **Contract Specification Layer** (`algo_qed.contracts`)
   - Decorators: `@requires`, `@ensures`, `@invariant`, `@decreases`, `@modifies`, `@raises`, `@contract`, `qed_assert`.
   - Safe restricted AST parser (`SafeContractParser`) — zero `eval()` or `exec()`.
   - Static decorator extractor (`extract_contract_spec`) — never imports untrusted source files.

2. **Language Frontends** (`algo_qed.frontends`)
   - `python`: Full static AST-to-IR translator preserving source locations and explicit `UnsupportedStmt` markers for unsupported syntax.
   - `go`: Planned (Phase 3); explicitly raises `UnsupportedSyntaxError`.
   - `cpp`: Planned (Phase 3); explicitly raises `UnsupportedSyntaxError`.

3. **Universal Typed IR** (`algo_qed.ir`)
   - Language-independent expressions, statements, types (`IntType(bit_width=None)` for Python arbitrary-precision ints vs fixed-width types for Go/C++), and source spans.

4. **Language Semantics** (`algo_qed.semantics`)
   - Exact Python integer semantics (`//` floor division, `%` Python modulo, negative indexing, truthiness, boolean-as-int promotion).
   - Explicit verification status taxonomy (`VERIFIED`, `DISPROVEN`, `BOUNDED_VERIFIED`, `INCONCLUSIVE`, `UNSUPPORTED`, `INVALID_CONTRACT`, `ERROR`).

5. **Symbolic Execution & Verification Condition Generator** (`algo_qed.symbolic`, `algo_qed.verification`)
   - Precondition satisfiability (vacuity detection).
   - Path-sensitive symbolic execution with feasibility pruning.
   - Inductive loop verification (`invariant` initialization + preservation + `decreases` termination) and explicitly flagged bounded loop unrolling (`BOUNDED_VERIFIED`).
   - Function call contract composition and recursive `@decreases` checking.
   - Runtime safety obligations (division/modulo by zero, sequence bounds, assertions, unexpected exceptions).
   - Frame condition checks (`@modifies`).

6. **SMT Solver Backend** (`algo_qed.solvers`)
   - `z3`: Primary backend supporting integer/real arithmetic, booleans, sequences, strings, arrays, quantifiers, model extraction, timeouts, and SMT-LIB2 export.
   - `cvc5`: Planned (Phase 4); explicitly raises `BackendUnavailableError`.

7. **Counterexample Engine & Isolated Sandbox** (`algo_qed.counterexamples`, `algo_qed.security`)
   - Extracts concrete models from Z3 SAT responses.
   - Replays standalone Python functions in an isolated subprocess (`python -I -S`) with CPU/memory/timeout limits and restricted builtins.

8. **Proof Artifacts & Reporting** (`algo_qed.proofs`, `algo_qed.reporting`)
   - SHA-256 source and specification hashes, solver version, assumptions, bounds, SMT-LIB2 export, and `independently_checked: false` until verified by an external checker.
   - Human-readable and JSON reporting formatters.

9. **ALGO(n) Integration** (`algo_qed.integrations`)
   - `VerificationGate` cleanly separates `tests_passed`, `bounded_only`, `formally_verified`, and `learner_understanding_assessed`.
