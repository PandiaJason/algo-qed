# Contributing to ALGO(qed)

Thank you for helping push **ALGO(qed)** toward stronger, more trustworthy formal verification!

## Highest-Value Contributions

1. **Soundness bugs** — Any case where ALGO(qed) wrongly reports `VERIFIED` on an incorrect program is our **#1 priority**. Please open an issue using the *Soundness Bug* template.
2. **Semantic precision** — Differential tests comparing symbolic encodings against Python, Go, or C++ language specifications.
3. **Proof checker hardening** — Reducing the `trusted_rules` set in `src/algo_qed/proofs/checker.py`.
4. **Documentation & real-world examples** — Clear, reproducible examples showing bugs tests miss.

## Local Setup

```bash
git clone https://github.com/PandiaJason/algo-qed.git
cd algo-qed
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

## Non-Negotiable Rules

- **Never fabricate proofs** or weaken user-defined contracts.
- **Never use `eval()` or `exec()`** in contract parsing or static translation.
- **Never silently ignore unsupported syntax** — emit explicit `UNSUPPORTED` obligations.
- **Always include both positive and negative tests** for semantic changes.
- **Update [docs/capability_matrix.md](docs/capability_matrix.md)** whenever capabilities change.
