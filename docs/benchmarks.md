# Empirical Benchmarks

All numbers below are reproducible directly from this repository — zero cherry-picking, zero edits to target files.

## CPython 3.12 Standard Library Audit (Zero Contracts)

Command:

```bash
python benchmarks/stdlib_audit.py
```

Scope: 10 real CPython 3.12 stdlib files (`bisect.py`, `colorsys.py`, `operator.py`, `calendar.py`, `string.py`, `textwrap.py`, `stat.py`, `keyword.py`, `fnmatch.py`, `copyreg.py`) — **113 top-level functions**, **408.54 ms total** (**0.05 ms** median per function).

| Verdict | Count | Share | Meaning |
|---|---:|---:|---|
| `VERIFIED` | `28` | `24.8%` | Safety obligations & termination proved under modeled semantics |
| `DISPROVEN` | `14` | `12.4%` | Found unguarded div/mod by zero, bounds, or exception paths |
| `UNSUPPORTED` | `71` | `62.8%` | Explicitly rejected unmodeled Python features (never faked) |
| `ERROR` | `0` | `0.0%` | Zero internal verifier errors (reduced from `4` → `1` → `0`) |

### Top Unsupported / Error Reasons

1. Bitwise `&` (`11`)
2. Internal verification errors (`4`)
3. Non-`range()` `for` loops (`3`)
4. `isinstance()` calls (`3`)
5. Variadic `**kwargs` (`3`)
6. Unresolved module globals (`2`)
7. Floating-point modulo `%` (`2`)
8. Bitwise `<<` (`2`) and `|` (`2`)
9. Non-constant exponentiation `**` (`2`)

## Differential Fuzzing Suite

Command:

```bash
pytest tests/test_differential_fuzz.py
```

- **200 randomized positive functions** (random integers, `+`, `-`, `*`, `//`, `%`, branching): **200/200 `VERIFIED`** matching actual Python execution.
- **200 mutated negative functions** (off-by-one postcondition): **200/200 `DISPROVEN`**.

## Curated Edge-Case Suite (Happy-Path Tests vs ALGO(qed))

> Note: this is a curated suite of realistic boundary/contract bugs (not an external HumanEval/SWE-bench dataset).

Command:

```bash
python benchmarks/edge_case_suite.py
```

| Metric | Result |
|---|---:|
| Buggy Python functions passing happy-path tests | `20 / 20` |
| Caught by ALGO(qed) as `DISPROVEN` | **`20 / 20`** (`100%`) |
| Counterexamples confirmed by isolated replay | **`20 / 20`** (`100%`) |
| Correct control functions `VERIFIED ∎` | **`10 / 10`** (`0` false positives) |
| Go `strict` `int32` overflow caught | `true` |
| C++ `INT32_MIN / -1` UB caught | `true` |
| Total elapsed / median per function (with replay) | `1528.53 ms` / `35.18 ms` |

## Official OpenAI HumanEval Audit (164 Problems, Zero Contracts)

Un-cherry-picked scan of all **164 canonical solutions** from OpenAI's public `HumanEval.jsonl.gz` (zero edits, zero contracts):

```bash
python benchmarks/humaneval_audit.py
```

Total elapsed: **`12411.66 ms`** (**`0.08 ms`** median per problem).

| Verdict | Count | Share |
|---|---:|---:|
| `VERIFIED` | `9` | `5.5%` |
| `BOUNDED_VERIFIED` | `28` | `17.1%` |
| `DISPROVEN` | `4` | `2.4%` |
| `UNSUPPORTED` | `123` | `75.0%` |
| `ERROR` | `0` | `0.0%` |

<sub>Progression (zero edits, zero contracts): `22 → 30 → 41` problems handled (`BOUNDED_VERIFIED` rose `9 → 18 → 28`, `DISPROVEN` rose `3 → 4`, `UNSUPPORTED` dropped `142 → 134 → 123`) while keeping **`0` errors**.</sub>

### Real Counterexamples Found in Canonical Solutions (Without Preconditions)

- **`HumanEval/4` (`mean_absolute_deviation`)** → `len(numbers) != 0 (division by zero)` with `numbers = []`
- **`HumanEval/35` (`max_element`)** → `IndexError on l[0]` with `l = []`
- **`HumanEval/46` (`fib4`)** → `IndexError on results[n]` with `n = -5`
- **`HumanEval/49` (`modp`)** → `p != 0 (modulo by zero)` with `n = 1, p = 0`

### Top Coverage Blockers on HumanEval

1. `len()` on unsupported sorts (`8`)
2. Local `import` statements (`7`)
3. `sorted()` calls (`6`)
4. `lambda` expressions (`5`)
5. `str()` calls (`4`)
6. `set()` / `isinstance()` / `.join()` / `list()` / tuple-target comprehensions (`3` each)

## 3-Way Comparison: ALGO(qed) vs Random Fuzzing vs Hypothesis (`bigcode/humanevalpack`)

Reproducible zero-contract, no-crash comparison across all **164 problems** in `bigcode/humanevalpack` (Python split — both `buggy_solution` and `canonical_solution`):

```bash
python benchmarks/differential_comparison.py --data /path/to/humanevalpack_python.json --split buggy_solution
python benchmarks/differential_comparison.py --data /path/to/humanevalpack_python.json --split canonical_solution
```

| Metric | `ALGO(qed)` (Z3 + replay) | Random Fuzzing (1,000 trials) | Hypothesis `6.177.1` (200 ex., no shrink) |
|---|---:|---:|---:|
| **`buggy_solution` crashes caught** | `6` (`6/6` replay-confirmed) | `123` | `122` |
| **`buggy_solution` `VERIFIED` / `BOUNDED_VERIFIED`** | `10` / `25` | Cannot prove | Cannot prove |
| **`buggy_solution` `UNSUPPORTED` / `ERROR`** | `123` / **`0`** | `0` | `0` |
| **`buggy_solution` median / total time** | **`0.64 ms`** / `12.80 s` | `0.06 ms` / `7.57 s` | `1.92 ms` / `11.27 s` |
| **`canonical_solution` crashes caught** | `4` (`4/4` replay-confirmed) | `123` | `121` |
| **`canonical_solution` `VERIFIED` / `BOUNDED_VERIFIED`** | `9` / `28` | Cannot prove | Cannot prove |
| **`canonical_solution` `UNSUPPORTED` / `ERROR`** | `123` / **`0`** | `0` | `0` |
| **`canonical_solution` median / total time** | **`0.67 ms`** / `13.09 s` | `0.05 ms` / `6.57 s` | `1.94 ms` / `12.50 s` |

### Honest Takeaways
1. **Coverage is ALGO(qed)'s main gap vs dynamic testers.** Random fuzzing and Hypothesis run arbitrary Python immediately; ALGO(qed) honestly reports `UNSUPPORTED` on `123/164` (`75.0%`).
2. **Where fuzzing/Hypothesis hit `~123` crashes even on `canonical_solution`:** Most of those are unconstrained missing-precondition crashes (e.g., empty lists, wrong fallback types for untyped params) that standard unit tests never pass.
3. **Where ALGO(qed) wins:**
   - **Mathematical proof (impossible for fuzzers):** `10` `buggy_solution`s and `9` `canonical_solution`s were **proven crash-free for all inputs** (`VERIFIED ∎`), with **`0` verifier errors** and **`100%` replay confirmation** (`6/6` and `4/4`).
   - **Speed vs Hypothesis:** **`~3×` faster median latency** (`0.64 ms` vs `1.92 ms` per function).
   - **Beat Hypothesis on 1 problem in each split** (`qed=1, fuzz=1, hyp=0`: `1` in `buggy_solution`, `1` in `canonical_solution`).
4. **Scientific honesty:** On *uncontracted* easy-to-hit crashes (`[]`, `0`, `-1`), fuzzers already find everything ALGO(qed) finds (plus the `123` functions ALGO(qed) doesn't model yet). Z3's unique advantage is **exhaustiveness** (proving no failing input exists) and **narrow-constraint bugs** (`x == 4281739`, `INT32_MIN / -1`, functional contract violations).

## Narrow-Constraint & Functional-Contract 3-Way Comparison

Synthetic benchmark explicitly testing **where SMT shines vs dynamic fuzzing** (10 narrow-constraint buggy functions + 5 clean controls, identical `@requires`/`@ensures` specification for all 3 tools):

```bash
python benchmarks/contract_comparison.py
```

| Metric | `ALGO(qed)` (Z3 + replay) | Random Fuzzing (1,000 trials) | Hypothesis `6.177.1` (1,000 ex., no shrink) |
|---|---:|---:|---:|
| **Narrow-constraint bugs caught** | **`10 / 10`** (`10/10` replay-confirmed) | `0 / 10` (`0%`) | `2 / 10` (`20%`) |
| **Clean controls proven** | **`5 / 5` `VERIFIED ∎`** (`0` false positives) | Cannot prove | Cannot prove |
| **Median latency per function** | **`39.04 ms`** (incl. subprocess replay; `~12 ms` pure proof) | `0.97 ms` | `188.66 ms` (`~4.8×` slower than `ALGO(qed)`) |

<sub>Note: Hypothesis caught `two_var_equality_trap` and `boundary_32bit_overflow_like` via its smart boundary/copy heuristics, and missed the other 8 (e.g., `x == 4281739`, `a * 3 - b == 1337 and a > 1000`, `key == 777777 and d == 0`, `n % 99991 == 42`).</sub>

## Before / After Bug-Fix Proof Showcase (Python, Go, C++)

Zero-import comment contracts (`# @requires` / `// @requires`) proving classic real-world bug patterns fail before the fix and pass **`VERIFIED ∎`** after the fix:

```bash
python benchmarks/before_after_fixes.py
```

| Language | Bug Pattern | Before Fix | Counterexample | After Fix |
|---|---|---|---|---|
| **Python** | Balance withdrawal edge case | `DISPROVEN` (`46.1 ms`, replay-confirmed) | `balance=0, amount=1` | **`VERIFIED ∎`** (`12.6 ms`) |
| **Python** | Unguarded dict lookup (`KeyError`) | `DISPROVEN` (`64.7 ms`, replay-confirmed) | `code=""` | **`VERIFIED ∎`** (`10.6 ms`) |
| **Go** | Binary-search midpoint `int32` overflow (`strict`) | `DISPROVEN` (`390.4 ms`) | `lo=8192, hi=2147483647` | **`VERIFIED ∎`** (`326.6 ms`) |
| **C++** | `INT32_MIN / -1` division UB | `DISPROVEN` (`213.4 ms`) | `a=-2147483648, b=-1` | **`VERIFIED ∎`** (`41.4 ms`) |
| **C++** | `-INT32_MIN` negation UB | `DISPROVEN` (`38.5 ms`) | `x=-2147483648` | **`VERIFIED ∎`** (`44.1 ms`) |
