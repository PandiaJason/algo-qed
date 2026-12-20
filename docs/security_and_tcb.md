# Security & Trusted Computing Base (TCB)

## Security Guarantees

1. **No Code Execution During Parsing or Verification**:
   - All source files are parsed with `ast.parse()`. Untrusted modules are never imported or executed during verification.
2. **No `eval()` or `exec()` in Contract Parsing**:
   - `SafeContractParser` parses contract strings with `ast.parse(mode="eval")` and translates only an explicit allowlist of AST nodes.
   - Forbidden calls (`eval`, `exec`, `open`, `__import__`, `getattr`, `setattr`, `delattr`, `globals`, `locals`, `system`, `popen`, etc.) and dunder attributes/names are rejected with `InvalidContractError`.
3. **Isolated Counterexample Replay**:
   - When confirming counterexamples concretely, `replay_counterexample()` executes only standalone Python functions inside an isolated subprocess (`python -I -S`) with minimal environment variables, restricted builtins, CPU/address-space limits, and a strict wall-clock timeout.
4. **Input Validation & Resource Bounds**:
   - Source files are validated for existence, regular file type, and size limit (`1 MiB` default).
   - Symbolic execution enforces `max_paths`, `max_loop_unroll`, `max_recursion_depth`, `solver_timeout_ms`, and `max_memory_mb`. Hitting a limit never yields `VERIFIED`.

## Trusted Computing Base (TCB)

The correctness of a `VERIFIED` result depends on:

1. Python's standard library `ast` parser.
2. `algo_qed.contracts.parser` (contract string → `IRExpr`).
3. `algo_qed.frontends.python.translator` (Python AST → `FunctionIR`).
4. `algo_qed.semantics.python_semantics` (Python operator encodings).
5. `algo_qed.symbolic.engine` and `algo_qed.verification.vcg` (path-sensitive VC generation).
6. Z3 SMT solver (`z3-solver` 5.5.0.0) and its internal decision procedures.

Note: Independent proof certificate checking (Phase 4) and verified machine-code compilation/translation validation (Phase 6) are planned future capabilities.
