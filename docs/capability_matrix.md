# Capability & Limitation Matrix

| Capability | Status | Notes |
|---|---|---|
| Python AST static frontend | **IMPLEMENTED** | Never imports/executes untrusted source |
| Safe contract parser (`@requires`, `@ensures`, `@contract`, etc.) | **IMPLEMENTED** | Strict AST allowlist, zero `eval()`/`exec()` |
| Arbitrary-precision integer arithmetic (`+`, `-`, `*`, `//`, `%`, `/`, small `**`) | **IMPLEMENTED** | Exact Python floor div and modulo semantics |
| Precondition satisfiability (vacuity detection) | **IMPLEMENTED** | Contradictory preconditions return `INVALID_CONTRACT` |
| Postcondition verification (`P ∧ I ∧ ¬Q`) | **IMPLEMENTED** | Backed by Z3 |
| Runtime safety (div/mod by zero, sequence bounds) | **IMPLEMENTED** | Handles negative indexing & short-circuit `and`/`or` guards |
| Inductive loop verification (`invariant`) | **IMPLEMENTED** | Init, preservation, exit continuation |
| Bounded loop unrolling | **IMPLEMENTED** | Explicitly reported as `BOUNDED_VERIFIED` |
| Termination proofs (`@decreases` / `decreases`) | **IMPLEMENTED** | Loops and recursive functions |
| Function call contract composition | **IMPLEMENTED** | Asserts callee preconditions, assumes postconditions |
| Pre-state `old(...)` and `@modifies` frame checks | **IMPLEMENTED** | Tracks flattened object field updates |
| Quantifiers (`forall`, `exists`, `implies`) | **IMPLEMENTED** | Translated to Z3 quantifiers |
| Exception contracts (`@raises`) | **IMPLEMENTED** | Flags unexpected `raise` statements |
| Strings & sequences (concat, `len`, index, slice, `startswith`/`endswith`) | **IMPLEMENTED** | Via Z3 `StringSort` / `SeqSort` |
| List comprehensions, `enumerate()`, `sum`/`all`/`any` reductions | **IMPLEMENTED (subset)** | Single sync generator / simple target lowered to `ForRangeStmt`; bounded unless annotated |
| Pure nested helper `def` (non-closing) | **IMPLEMENTED** | Closures capturing enclosing locals explicitly emit `UNSUPPORTED` |
| Homogeneous dictionaries (`DictLit`, `d[k]`, `d[k] = v`, `get`, `in`, `len`) | **IMPLEMENTED (subset)** | Backed by Z3 value/presence arrays with real `KeyError` checks |
| Isolated counterexample replay | **IMPLEMENTED** | `python -I -S` subprocess with limits |
| Proof artifacts & SMT-LIB2 export | **IMPLEMENTED** | SHA-256 hashes, solver version, reproducible output |
| CLI (`verify`, `explain`, `replay`, `validate-asm`, `mcp`, `capabilities`) | **IMPLEMENTED** | CI/CD exit codes, text & JSON output, stdio MCP server |
| ALGO(n) `VerificationGate` | **IMPLEMENTED** | Separates tests from formal proof |
| Floating-point IEEE 754 rounding/NaN/Inf | **IMPLEMENTED (opt-in)** | `--float-mode ieee754` uses Z3 `Float64` + `RNE` rounding |
| Sets, multi-generator comprehensions, closures, `try`/`except`, `async`, generators | **UNSUPPORTED** | Explicitly emits `UNSUPPORTED` |
| Complex mutable heap aliasing | **UNSUPPORTED** | Not yet modeled |
| Go frontend | **IMPLEMENTED (subset)** | Real `go/parser` + signed/unsigned fixed-width bit-vector overflow checks |
| C++ frontend | **IMPLEMENTED (subset)** | Real Clang JSON AST (`-Xclang -ast-dump=json`) + signed/unsigned overflow UB checks |
| cvc5 solver backend | **PLANNED (Phase 4)** | Raises `BackendUnavailableError` |
| Proof DAG structural checker | **IMPLEMENTED (partial TCB)** | Checks Z3 proof DAGs (`mp`, `trans`, `symm`, `asserted`, root `false`); reports `trusted_rules` explicitly |
| Machine-code translation validator | **IMPLEMENTED (subset)** | Minimal 64-bit register ISA (`MOV/ADD/SUB/IMUL/NEG/CMP/J*/RET`) proven equivalent or divergent via Z3 |
