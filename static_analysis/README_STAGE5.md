# Stage 5 — normaliser and differ

The correctness gate. If this is wrong, nothing built on top means anything.

## Files added

| File | Does |
|---|---|
| `normalize.py` | Strips machine-specific values from facts; `audit()` finds leaks |
| `diff.py` | `delta(base, arm, gaps)` → added / removed / modified / indeterminate |
| `scripts/selftest_null_delta.py` | The null test |
| `tests/test_stage5_diff.py` | 29 tests |

**Modified:** `cli.py` — adds the `diff` command and normalises facts before writing.

## The four buckets

```
ADDED          in the arm, not in base
REMOVED        in base, not in the arm -- and we could SEE the arm
INDETERMINATE  in base, not in the arm -- but we were BLIND there
MODIFIED       same thing, different details
```

**INDETERMINATE is the point.** Without it, "the analyser could not read this
Cython file" and "the candidate deleted this call" produce identical output.
You would report drift that does not exist and nothing would tell you.

Before calling anything REMOVED, the differ asks the GapIndex whether it could
see there at all.

## Why MODIFIED needs a correlation key

Fact identity includes attrs, so a function whose body changed is strictly one
fact removed and another added. True, but unreadable:

```
REMOVED  defines Editor._index_columns  semantic_body_hash=aaa
ADDED    defines Editor._index_columns  semantic_body_hash=bbb
```

The correlation key is identity minus attrs. When exactly one fact on each
side shares a key, it is MODIFIED with an attribute-level diff.

When several share one — two `if` statements in the same function — there is
no principled pairing, so it falls back to add/remove. That is the honest
answer, not a guess.

Per-kind diff policies stay deferred until the Stage 6 ablation shows the
generic rule losing something.

## The null test

```bash
python -m static_analysis.scripts.selftest_null_delta
python -m static_analysis.scripts.selftest_null_delta --repo psf/requests
```

Analyses the same source twice, from two different directories, and demands an
empty difference.

It sounds pointless. It is the most important test in the layer. If the
pipeline sometimes returns facts in a different order, or embeds a temp
directory in a span, then some of your reported differences are tool noise and
you cannot tell which.

Four checks per repo: no machine-specific leaks, byte-identical serialisation,
empty null delta, stable gap report.

Verified results:

```
psf/requests                    782 facts,  0 gaps   PASS
django/django                 24699 facts,  0 gaps   PASS
scikit-learn/scikit-learn     22798 facts, 77 gaps   PASS
```

Three repos on purpose: plain Python, metaprogramming-heavy, and a compiled
boundary. A normalisation bug can pass on one and fail on another.

**Put this in CI.** Every extractor you add is a new chance to leak something
unstable, and you want it to fail the moment it happens.

## Running it

```bash
python -m static_analysis.cli extract django__django-14434
python -m static_analysis.cli diff   django__django-14434
```

`diff` writes `delta.json` per arm and prints a summary:

```
   delta_gold       +0 -0 ~2 ?0
   delta_candidate  +0 -0 ~2 ?0

   gold:
       ~ defines  Editor._create_unique_sql  [semantic_body_hash,source_body_hash]
   candidate:
       ~ defines  Editor._index_columns      [semantic_body_hash,source_body_hash]

   innermost symbols -- gold 1, candidate 1, both 0
   -> DISJOINT: the two patches say nothing about the same symbol.
```
