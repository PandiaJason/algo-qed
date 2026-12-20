# ALGO(qed) Semantic Specification

## Core Verification Obligation

For a function with precondition `P`, implementation path semantics `I`, and postcondition `Q`:

- **Validity check**: `P ∧ I ⇒ Q`
- **Solver query**: check satisfiability of `P ∧ I ∧ ¬Q`
  - `UNSAT` → `PROVEN` (no counterexample exists within the encoded semantics and assumptions)
  - `SAT` → `DISPROVEN` (model extracted as a counterexample and optionally replayed concretely)
  - `UNKNOWN` → `INCONCLUSIVE` (uncertainty preserved)
  - `ERROR` → `ERROR`

## Vacuity Detection

Before verifying postconditions, ALGO(qed) checks satisfiability of `P`.
If `P` is `UNSAT`, the function is marked `INVALID_CONTRACT` (contradictory/vacuous precondition) and is never reported as `VERIFIED`.

## Python Semantic Rules (`python-arbitrary-precision-int-v1`)

| Construct | Formal Model |
|---|---|
| `int` | Mathematical unbounded integer (`z3.IntSort()`) |
| `bool` | Boolean (`z3.BoolSort()`), promoted to `1`/`0` in arithmetic contexts |
| `float` | Exact rational/real arithmetic (`z3.RealSort()`) — *IEEE 754 rounding/NaN/Inf not yet modeled* |
| `a // b` | Exact Python floor division toward −∞ (requires `b != 0`) |
| `a % b` | Exact Python modulo preserving divisor sign (requires `b != 0`) |
| `a / b` | Real division (requires `b != 0`) |
| `s[i]` | Normalized negative indexing (`i + len(s)` if `i < 0`), bounds check `-len(s) <= i < len(s)` |
| `s[a:b]` | Clamped substring/subsequence extraction |
| `a ** k` | Exact integer power for small constant `0 <= k <= 12` |
| `old(e)` | Evaluates `e` in the saved entry-state symbolic environment |
| `forall`/`exists` | First-order Z3 quantifiers (`z3.ForAll`, `z3.Exists`) |
| `while` with `invariant` | Inductive verification (init + preservation + exit assumption) |
| `while` without `invariant` | Bounded unrolling up to `max_loop_unroll`; result is `BOUNDED_VERIFIED` |
| `decreases(m)` | Well-founded measure: `m >= 0` and strictly decreases on each loop iteration / recursive call |

## Soundness Limitations

- Floating-point values are modeled as exact reals (`z3.RealSort()`), not IEEE 754 bit-vectors.
- Dynamic aliasing across arbitrary mutable object graphs is not yet modeled.
- Unannotated loops are bounded and explicitly reported as `BOUNDED_VERIFIED`, never `VERIFIED`.
- Z3 results are not independently checked proof certificates (`independently_checked` is always `false`).
- Source-level verification does **not** establish compiled bytecode or machine-code equivalence.
