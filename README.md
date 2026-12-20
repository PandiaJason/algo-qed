<h1 align="center">ALGO(qed) ∎</h1>
<p align="center"><i>Check every possible input — not just a few tests.</i></p>

<p align="center">
  <a href="https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml"><img src="https://github.com/PandiaJason/algo-qed/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <a href="https://pypi.org/project/algo-qed/"><img src="https://img.shields.io/pypi/v/algo-qed.svg" alt="PyPI"/></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue.svg" alt="Python"/>
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License"/>
  <img src="https://img.shields.io/badge/backend-Z3%20SMT-3fb950.svg" alt="Z3 SMT"/>
  <img src="https://img.shields.io/badge/status-experimental-orange.svg" alt="Status"/>
</p>

<p align="center">
  <b>ALGO(qed) is a free tool that uses math (Z3) to catch bugs in your Python, Go, and C++ code — without learning a new language.</b>
</p>

<p align="center"><b>AI writes code. You write the rule. ALGO(qed) proves if it's true.</b></p>

---

## The Problem (in 10 seconds)

Normal unit tests only check the few examples you remember to type (like `x = 2` or `x = 5`).

If your code breaks on `x = 0`, an empty string `""`, `count = 0`, or a giant number like `987654321012345`, **tests pass — and the bug ships.**

**ALGO(qed)** reads your code and asks a math solver (**Z3**):
> *"Is there ANY input anywhere that can break my rule?"*

- If **NO** → **`VERIFIED ∎`** (proven for every input in the modeled rules)
- If **YES** → **`DISPROVEN`** (gives you the exact input that breaks your code)
- If **Unsure / Too big** → **`BOUNDED_VERIFIED`** or **`INCONCLUSIVE`** (never fakes a pass)

---

## See It Catch 6 Bugs That Pass Unit Tests

Every function below passes normal unit tests. ALGO(qed) breaks **all 6** in under a second:

<p align="center">
  <img src="docs/demo.svg?v=4" alt="ALGO(qed) Terminal Demo" width="100%"/>
</p>

Try it yourself:

```bash
pip install algo-qed
python examples/ai_bugs_tests_miss.py
```

No random fuzzing. No guessing. No AI deciding the answer.

---

## How It Works

<p align="center">
  <img src="docs/architecture.svg?v=4" alt="ALGO(qed) Verification Pipeline" width="100%"/>
</p>

1. You write your normal code plus a short rule (`@requires` = allowed inputs, `@ensures` = guaranteed output).
2. ALGO(qed) reads your code **without running it** (safe for untrusted code).
3. It translates your code into math equations and sends them to **Z3**.
4. Z3 either proves no bug exists (`VERIFIED ∎`) or hands you a concrete failing input (`DISPROVEN`).

---

## Quick Start

### 1. Python

```python
from algo_qed import requires, ensures, verify

@requires("x >= 0")            # input rule: x is 0 or positive
@ensures("result == x * 2")    # output rule: result must equal x * 2
def double(x: int) -> int:
    return x * 2

print(verify(double))
```

Output:

```text
ALGO(qed)
────────────────────────────────
Function: double

Precondition satisfiability  PASS
Postcondition                PROVEN
Runtime safety               PROVEN
Termination                  PROVEN

Overall status: VERIFIED ∎
```

### 2. C++ (catches crashes & Undefined Behaviour)

```bash
algo-qed verify examples/cpp_math.cpp
```

Catches bugs like `x * 2` overflowing a 32-bit `int`, `-INT32_MIN`, and `INT32_MIN / -1`.

### 3. Go (catches overflow & division by zero)

```bash
# Exact Go rules (signed integers wrap around in Go)
algo-qed verify examples/go_math.go

# Extra-strict mode (treat any integer overflow as a bug)
algo-qed verify examples/go_math.go --overflow-mode strict
```

### 4. More Tools Built In

```bash
# Catch floating-point rounding bugs (like 0.1 + 0.2 != 0.3)
algo-qed verify examples/double.py --float-mode ieee754 --check-proofs

# Check that a tiny compiled assembly version matches the Python function
algo-qed validate-asm examples/double.py --function double

# Connect to AI coding agents via MCP (the AI still cannot fake a pass)
algo-qed mcp
```

### 5. Use in GitHub Actions

```yaml
- uses: PandiaJason/algo-qed@main
  with:
    target: examples/double.py
    overflow-mode: auto   # auto | ub | wrap | strict
    float-mode: real      # real | ieee754
```

---

## What Each Result Means

| Result | Plain-English Meaning | Exit Code |
|---|---|---|
| **`VERIFIED ∎`** | No input can break your rule (within the modeled language rules) | `0` |
| **`BOUNDED_VERIFIED`** | No bug found up to a loop limit (not a full proof for all sizes) | `0` |
| **`DISPROVEN`** | Found a real input that breaks your code or rule | `1` |
| **`INVALID_CONTRACT`** | Your `@requires` rule contradicts itself (impossible input) | `2` |
| **`INCONCLUSIVE`** | Solver ran out of time or could not decide | `3` |
| **`UNSUPPORTED`** | Your code uses a feature ALGO(qed) does not model yet | `4` |
| **`ERROR`** | Something failed while running the verifier | `5` |

---

## What Works Today (Honest Status)

ALGO(qed) is early (`v0.1.0`, experimental). We clearly mark what is built vs what is still in progress:

| Feature | Status | Plain-English Notes |
|---|---|---|
| Python code (`ast`) | **Working** | Numbers, booleans, strings, lists, branches, loops, simple classes, exceptions |
| Go code (`go/parser`) | **Working (subset)** | Fixed-width integers, overflow modes (`auto` / `strict`), division by zero |
| C++ code (Clang) | **Working (subset)** | Fixed-width integers, catches signed overflow, `-INT_MIN`, `INT_MIN / -1` UB |
| Decimal rounding mode | **Working (opt-in)** | `--float-mode ieee754` catches bugs like `0.1 + 0.2 != 0.3` |
| Loop & recursion checks | **Working** | Full proofs with `invariant`/`decreases`; otherwise labeled `BOUNDED_VERIFIED` |
| Counterexample replay | **Working** | Re-runs failing Python inputs in an isolated sandbox to double-check them |
| Proof checker | **Partial** | Checks Z3 proof steps structurally; lists any trusted Z3 rules openly |
| Assembly equivalence | **Small subset** | Works on simple integer functions in a modeled 64-bit register ISA |
| AI agent MCP server | **Working** | Run `algo-qed mcp` — zero extra packages needed |
| Second solver (`cvc5`) | **Planned** | Not yet installed/integrated |
| Complex pointers / aliasing | **Not yet** | Safely reported as `UNSUPPORTED` instead of guessing |

See [docs/capability_matrix.md](docs/capability_matrix.md) and [docs/security_and_tcb.md](docs/security_and_tcb.md) for technical details.

---

## How It Compares

| Feature | **ALGO(qed)** | Dafny / Verus | CrossHair | Rattle |
|---|---|---|---|---|
| **Need a new language?** | **No** (Python, Go, C++ subsets) | Yes | No (Python) | Yes (Rust-like) |
| **Solver** | Z3 | Z3 | Z3 | AnTT |
| **C++ UB vs Go wraparound** | **Yes (`--overflow-mode`)** | N/A | N/A | N/A |
| **IEEE 754 float mode** | Opt-in (`Float64`) | Partial | Limited | — |
| **Proof checker** | Partial (lists trusted rules) | Z3 / Boogie | No | Full kernel |
| **Machine-code proofs** | Small 64-bit subset | No | No | Verified x86-64 |
| **Built-in MCP server** | **Yes (`algo-qed mcp`)** | No | No | Agent-oriented |

---

## Good Fit vs Bad Fit

**Great for:**
- Double-checking AI-generated helper functions
- Money, quota, balance, and rate-limiter math (making sure values never go negative or overflow)
- Small C++/Go index, buffer-size, and arithmetic helpers
- Teaching *why* code is right, not just passing 5 test cases

**Not built for (yet):**
- Whole web apps, UIs, database queries, or network services
- Heavily dynamic Python frameworks or complex C++ raw-pointer programs
- Cryptographic proofs or full CPU binary certification

---

## Security

- Never uses `eval()` or `exec()` to read your rules.
- Never runs your source file while checking it.
- Replays failing counterexamples inside a restricted, timed-out subprocess (`python -I -S`).

## Docs

- [Architecture](docs/architecture.md)
- [Semantic Specification](docs/semantics.md)
- [Security & Trusted Computing Base](docs/security_and_tcb.md)
- [Capability Matrix](docs/capability_matrix.md)
- [Changelog](CHANGELOG.md)

## Roadmap

- [x] Python, Go, and C++ static frontends
- [x] Language-accurate C++ UB vs Go wraparound overflow modes
- [x] Opt-in IEEE 754 `Float64`, proof DAG checker, minimal 64-bit ASM validator
- [x] Built-in `algo-qed mcp` server, GitHub Action, PyPI `0.1.0`
- [ ] `cvc5` second solver for cross-checking
- [ ] Stronger proof checking (fewer trusted rules)
- [ ] Go slices/loops & C++ pointers/arrays
- [ ] Larger differential fuzzing suite

## Related Projects

- **[OwnedC](https://github.com/PandiaJason/OwnedC)** — Ownership & memory safety for standard C without rewriting your codebase.
- **[qi-sort](https://github.com/PandiaJason/qi-sort)** — Cache-aware radix sorting library for modern CPUs.

## Contributing & License

Found a bug where ALGO(qed) wrongly says `VERIFIED`? That is our **#1 priority** — please open a *Soundness Bug* issue. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

```bash
git clone https://github.com/PandiaJason/algo-qed.git
cd algo-qed
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

Licensed under the [MIT License](LICENSE).

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=PandiaJason/algo-qed&type=Date)](https://star-history.com/#PandiaJason/algo-qed&Date)

<p align="center"><b>If ALGO(qed) caught a bug your tests missed, consider giving it a star ⭐</b></p>

<p align="center"><b>ALGO(qed) — Beyond testing. Towards proof. ∎</b></p>
