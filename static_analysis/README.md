# SDSL — Static Evidence Layer, Stage 3 (data model)

The shapes every analyser writes into. No analysers here — pure schema.

Built before Stage 4 because everything downstream depends on these
definitions. Get the identity rule wrong and Stage 4 produces facts you have
to regenerate.

---

## Files

| File | Holds |
|---|---|
| `schema.py` | `Fact`, `Gap`, `Symbol`, `Span`, `Observation`, `FactKind` |
| `factset.py` | `FactSet` (canonical output), `GapIndex` (blindness lookup) |
| `keys.py` | Cache keys, including the profile hash |
| `tests/` | 28 tests pinning the three rules |

```bash
python -m pytest static_analysis/tests -q                # 28 passed
python -m pytest input/tests static_analysis/tests -q    # 63 passed

python -m static_analysis.scripts.demo_stage3            # see the rules run
```

Stage 3 is a library, not a command. The demo script is optional -- the tests
already prove everything it prints. Run it if you want to watch the rules
behave rather than read assertions.

---

## Rule 1 — identity excludes anything that moves

```python
def identity(self):
    return (kind, subject.qname, object.qname, relation, sorted(attrs))
```

**Excluded on purpose:** `span`, `path`, `confidence`, `observations`.

Why. A patch that inserts three lines shifts every line below it. If spans
were part of identity, applying a patch would make *every* fact in that file
look different:

```
A patch inserts 3 lines at the top of a file.
  facts differing: 0        <- correct

Now a real change: one call retargeted.
  added:   1  ['m.f7 -> m.NEW_helper']
  removed: 1  ['m.f7 -> m.helper']
```

Spans are still written out — they're evidence, just not identity.

`path` is excluded for a subtler reason: the same data flow routed through a
helper the patch renamed produces a different path string. Show the route;
don't judge equality by it.

`fact_id` is **derived** from identity, not random, so the same fact gets the
same id in every arm on every machine. `CL-3f2a1b9c04` means something across
runs.

---

## Rule 2 — blindness is a Gap, not a low-confidence Fact

Three different statements:

```
A calls B                      → Fact, confidence definite|possible
we did not find A → B          → absence of a Fact
we could not analyse A's calls → Gap
```

`Confidence` has no `unavailable` value. It can't be expressed as a Fact,
enforced by the type.

**Why it matters.** The differ (Stage 5) will ask, before saying "the candidate
removed X": *could we even see X?*

```
sklearn.cluster._k_means_common.update  -> INDETERMINATE (we were blind)
sklearn.tree.DecisionTree.fit           -> REMOVED (real)
```

Without that check, a Cython boundary reads as a deletion and you report drift
that doesn't exist.

A gap report nothing reads is decoration. `GapIndex` is what makes it
protective.

---

## Rule 3 — `degraded` is not `absent`

| Severity | Means | Example |
|---|---|---|
| `degraded` | Saw less than it wanted | Pyright returns `Unknown` on xarray's `**kwargs` |
| `absent` | No evidence **can** exist | Call enters `.pyx`; astropy `.c` extension |

Averaging these would let Stage 6 treat "a bit unsure" like "completely
blind". `absent` always wins when both cover the same symbol.

---

## Naming: `statically_reachable_from`

Never `reachable_from`. What CodeQL finds is a path in the call graph it was
able to model — not proof the code executes. Python's decorators, dynamic
dispatch, registration and monkey-patching make the stronger claim false.

This wording ends up in the paper. There's a test pinning it.

---

## Cache keys include the profile

Learned on `astropy__astropy-14995`. The profile gained `examples` in
`skip_dirs` and the fingerprint moved from 1034 files to 1023. Nothing broke —
but two runs stopped being comparable, silently.

With `tree_hash` alone as the key, the second run would have reused results
computed under the old profile.

```python
evidence_key(tree_hash, profile, tool, tool_version, query_version)
```

`notes` is excluded — documentation is not a setting, and editing it must not
invalidate a cache.

**Two levels for CodeQL:**

```
database_key = tree + profile + cli version + extractor version
query_key    = database key + query pack + seeds
```

Django database builds take minutes; queries take seconds. Editing `calls.ql`
must not rebuild the database. That split is the main advantage of CodeQL's
design and it's easy to throw away by keying both the same way.

---

## Fact kinds

| Source | Kinds |
|---|---|
| LibCST | `defines`, `branches_on`, `raises`, `catches` |
| The patch itself | `adds_file`, `removes_file` |
| CodeQL | `calls`, `reads`, `writes`, `controls`, `may_flow_to`, `depends_on`, `statically_reachable_from` |
| Pyright | `returns_type`, `param_type` |

`adds_file` needs no analyser and came out of a real observation:
`astropy__astropy-14995` — gold changed 1 file, the candidate changed 2,
leaving a `reproduce.py` scratch script at the repo root. Base 1034 files,
candidate 1035.

That's a real difference in what the patch does to the repository, it's
deterministic, and it's free. Whether it counts as *semantic* drift is Stage
6's call — it's a scope difference, which is what the 5B judge is for.

---

## Next: Stage 4 — LibCST extractor

The first real analyser. Emits `defines`, `branches_on`, `raises`, `catches`
with two body hashes per symbol:

```
semantic_body_hash  comments and docstrings stripped
source_body_hash    exact normalised source
```

Both changed → real code change.
Only `source` changed → comment or docstring only.

Gold patches often carry a comment explaining the fix. That's a direct intent
hint the candidate won't have. Two hashes let you detect and quarantine it.
