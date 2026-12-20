# Capability & Limitation Matrix

| Capability | Status | Notes |
|---|---|---|
| Python AST static frontend | **IMPLEMENTED** | Never imports/executes untrusted source |
| Safe contract parser (`@requires`, `@ensures`, `@contract`, etc.) | **IMPLEMENTED** | Strict AST allowlist, zero `eval()`/`exec()` |
| Arbitrary-precision integer arithmetic (`+`, `-`, `*`, `//`, `%`, `/`, small `**`) | **IMPLEMENTED** | Exact Python floor div and modulo semantics |
| Precondition satisfiability (vacuity detection) | **IMPLEMENTED** | Contradictory preconditions return `INVALID_CONTRACT` |
| Postcondition verification (`P ∧ I ∧ ¬Q`) | **IMPLEMENTED** | Backed by Z3 |
| Runtime safety (div/mod by zero, sequence bounds) | **IMPLEMENTED** | Handles negative indexing |
| Inductive loop verification (`invariant`) | **IMPLEMENTED** | Init, preservation, exit continuation |
| Bounded loop unrolling | **IMPLEMENTED** | Explicitly reported as `BOUNDED_VERIFIED` |
| Termination proofs (`@decreases` / `decreases`) | **IMPLEMENTED** | Loops and recursive functions |
| Function call contract composition | **IMPLEMENTED** | Asserts callee preconditions, assumes postconditions |
| Pre-state `old(...)` and `@modifies` frame checks | **IMPLEMENTED** | Tracks flattened object field updates |
| Quantifiers (`forall`, `exists`, `implies`) | **IMPLEMENTED** | Translated to Z3 quantifiers |
| Exception contracts (`@raises`) | **IMPLEMENTED** | Flags unexpected `raise` statements |
| Strings & sequences (concat, `len`, index, slice, `startswith`/`endswith`) | **IMPLEMENTED** | Via Z3 `StringSort` / `SeqSort` |
| Isolated counterexample replay | **IMPLEMENTED** | `python -I -S` subprocess with limits |
| Proof artifacts & SMT-LIB2 export | **IMPLEMENTED** | SHA-256 hashes, solver version, reproducible output |
| CLI (`verify`, `explain`, `replay`, `capabilities`) | **IMPLEMENTED** | CI/CD exit codes, text & JSON output |
| ALGO(n) `VerificationGate` | **IMPLEMENTED** | Separates tests from formal proof |
| Floating-point IEEE 754 rounding/NaN/Inf | **UNSUPPORTED** | Currently uses exact reals (`z3.RealSort()`) |
| Arbitrary dicts, sets, comprehensions, `try`/`except`, `async`, generators | **UNSUPPORTED** | Explicitly emits `UNSUPPORTED` |
| Complex mutable heap aliasing | **UNSUPPORTED** | Not yet modeled |
| Go frontend | **PLANNED (Phase 3)** | Raises `UnsupportedSyntaxError` |
| C++ frontend | **PLANNED (Phase 3)** | Raises `UnsupportedSyntaxError` |
| cvc5 solver backend | **PLANNED (Phase 4)** | Raises `BackendUnavailableError` |
| Independent proof certificate checker | **PLANNED (Phase 4)** | `independently_checked` is always `false` |
| Machine-code verification (x86-64/ARM64/LLVM) | **PLANNED (Phase 6)** | Separate research subsystem |
