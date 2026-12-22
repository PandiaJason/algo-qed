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

Total elapsed: **`9726.56 ms`** (**`0.06 ms`** median per problem).

| Verdict | Count | Share |
|---|---:|---:|
| `VERIFIED` | `9` | `5.5%` |
| `BOUNDED_VERIFIED` | `18` | `11.0%` |
| `DISPROVEN` | `3` | `1.8%` |
| `UNSUPPORTED` | `134` | `81.7%` |
| `ERROR` | `0` | `0.0%` |

<sub>After adding `for x in seq:` loops and simultaneous tuple unpacking, handled problems rose from `22 → 30` (`+36%`) and `BOUNDED_VERIFIED` doubled (`9 → 18`) while keeping **`0` errors**.</sub>

### Real Counterexamples Found in Canonical Solutions (Without Preconditions)

- **`HumanEval/35` (`max_element`)** → `IndexError on l[0]` with `l = []`
- **`HumanEval/46` (`fib4`)** → `IndexError on results[n]` with `n = -5`
- **`HumanEval/49` (`modp`)** → `p != 0 (modulo by zero)` with `n = 1, p = 0`

### Top Coverage Blockers on HumanEval

1. Non-`range()` `for` loops (`25`)
2. List comprehensions (`22`)
3. Nested helper `FunctionDef` (`10`)
4. `len()` on unsupported sorts (`8`)
5. Local `import` statements (`7`)
6. Tuple unpacking assignment (`6`)
