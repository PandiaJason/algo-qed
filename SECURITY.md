# Security Policy

## Reporting a Vulnerability or Soundness Issue

ALGO(qed) treats all submitted source code and contract specifications as **untrusted input**.

If you discover:
- Code execution during parsing, contract extraction, or symbolic translation
- Sandbox escape in isolated counterexample replay (`algo_qed.security.sandbox`)
- A contract parser bypass allowing forbidden calls or dunder access
- A **critical soundness bug** where an unsafe/incorrect function is reported as `VERIFIED`

Please report it via a private GitHub Security Advisory on `PandiaJason/algo-qed`, or open an issue for non-exploit soundness bugs using the *Soundness Bug* template.

## Security Model Summary

- Static parsing only (`ast.parse`, `go/parser`, Clang JSON AST) — never imports or runs untrusted source during verification.
- Safe contract AST allowlist — zero `eval()` / `exec()`.
- Counterexample replay runs in an isolated subprocess (`python -I -S`) with timeouts and restricted builtins.
- See [docs/security_and_tcb.md](docs/security_and_tcb.md) for the full Trusted Computing Base.
