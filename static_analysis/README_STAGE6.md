# SDSL — Static Evidence Layer, Stage 6 (CodeQL)

LibCST answers *what did each patch change*. This answers *what does the
changed code have to do with the rest of the program*.

The distinction is the point. On `django__django-14434` the structural layer
already reports that gold and candidate touch **no symbol in common**. What it
cannot report is that those two symbols are caller and callee of each other —
and "the two patches went to different places" and "one fixed the caller, the
other fixed the callee" are different findings. Only the second matches what
the hand-written obligation checker concluded.

---

## Run it

```bash
python -m input.cli prepare          django__django-14434
python -m static_analysis.cli extract  django__django-14434   # LibCST, as before
python -m static_analysis.cli relate   django__django-14434   # CodeQL
python -m static_analysis.cli relations django__django-14434  # the report
python -m static_analysis.cli diff     django__django-14434   # both layers merged
```

`relate` needs the CodeQL CLI on `PATH`. Without it every relational fact
becomes an `absent` Gap and the run says so — it never looks like a repository
with no relations in it.

---

## What it emits

| Kind | Query | Says |
|---|---|---|
| `calls` | `calls.ql` | resolved call edges with one end in a changed symbol |
| `passes` | `passes.ql` | what produced the value at each argument of those calls |
| `reads` / `writes` | `reads.ql`, `writes.ql` | state a changed symbol loads or stores |
| `controls` | `controls.ql` | which calls a changed symbol's guards gate |
| `may_flow_to` | `mayflow.ql` | where a changed symbol's parameters end up |
| `depends_on` | `dependson.ql` | what the changed module imports |
| `statically_reachable_from` | `reachable.ql` | who reaches the changed symbol, depth ≤ 3 |

Plus `selfcheck.ql`, which emits no facts. See *Refusing to be silent* below.

Scale, measured: **115 facts** per arm on xarray-6461, **154** on django-14434.
Comparable to the structural delta, not swamping it.

---

## Seeds are data, not code

`seedSpan` and `analysedFile` are **external predicates**, supplied per run:

```
--external=seedSpan=seeds.csv  --external=analysedFile=files.csv
```

Compiling a query takes ~40 s; evaluating it takes ~15 s. Baking the seed set
into the QL would make every instance and every arm a different program —
nine queries × three arms × six instances is over an hour of pure
compilation. As data, the pack compiles once and the cache holds.

It also keeps `keys.py` honest: the pack hash tracks the **queries**, the seed
digest tracks the **seeds**, exactly as `query_key(db_key, query_pack_hash,
seeds)` already assumed.

---

## The naming bridge

**CodeQL never builds a qualified name.** Every query reports `(file, line)`,
and the Python side resolves that against the LibCST `defines` spans.

Two independent implementations of one naming convention would disagree at
`src/` layouts, namespace packages and re-exports — and every disagreement
would surface as a fact present in one arm and absent in the other, which is
indistinguishable from real drift. One authority, one convention.

CodeQL gives a `Function` a **one-line** location — the `def` line, not the
body. Verified on xarray: `where` reports start 1743 and end 1743 for a
function running to 1820. So the join is *anchor line inside a LibCST span*,
innermost span wins. That is what puts a call inside a lambda on
`where.<lambda#1>` rather than on `where`.

An endpoint that lands in no known span is **not dropped silently** — it is
counted and reported as a `degraded` Gap on that file.

---

## Seeds are leaves

A class's body contains its methods, so changing one method marks the class
changed too — and a class span covers every method in it.

Measured on django-14434: seeding the class alongside the two changed methods
put all ~60 methods of `BaseDatabaseSchemaEditor` in scope and produced
**2167** facts for the base arm, against 154 with leaves only. Radius 1 stops meaning
anything at that point. Seeds are leaf symbols only.

---

## Refusing to be silent

`resolveCall` lives under `internal/` in the CodeQL Python pack. If an upgrade
moves it, the calls query returns zero rows — indistinguishable from a
repository whose changed symbols call nothing.

This layer has been caught by that shape twice: a profile matching no files
reported a clean run with zero facts, and an unverified `--repo` produced a
perfect fabricated drift signal. Both silent.

So `selfcheck.ql` asks the database a question whose answer is known. A Python
repository has calls in it. Zero resolved calls means the call graph is
unavailable, and the extractor refuses to emit relational facts at all.

Every failure mode ends in a Gap, never an exception and never an absence:

| Situation | Result |
|---|---|
| `codeql` not on PATH | `absent` gap, every kind |
| database build failed | `absent` gap, every kind |
| a query failed or timed out | `absent` gap, that kind |
| self-check found no call graph | `absent` gap, every relational kind |
| an endpoint matched no symbol | `degraded` gap, that file |

One live example: the JVM prints `Picked up JAVA_TOOL_OPTIONS` to stderr in
some environments. Merging stderr into stdout put that line in front of the
JSON from `bqrs decode`, every query parsed to nothing, and the first full run
reported three arms with **0 facts and no error**. Decoding now reads stdout
alone, and `_decode` returning `None` makes any recurrence a Gap.

---

## Builtins are tagged, not filtered

The first instinct is to drop `getattr`, `len`, `True` as noise. On
xarray-6461 that would delete the entire finding:

```
gold:      + reads where.<lambda#1> -> getattr   [readform=builtin]
candidate: + reads where.<lambda#1> -> len       [readform=builtin]
```

`getattr(x, "attrs", {})` against `attrs[1] if len(attrs) > 1 else {}`. One
asks the object for its attributes; the other measures the list and picks by
position. That is the whole drift, and it is two facts.

So builtins are kept and labelled. `True`/`False`/`None` appear in every arm
and cancel in the delta; the label makes them easy to drop downstream without
losing the informative ones.

---

## Test files are tagged, not filtered

Profiles disagree: django and sphinx skip `tests/`, xarray, sympy and astropy
do not. So CodeQL finds inbound callers in test files for some repositories
and not others — 51 of xarray's 130 analysed files are tests.

Those facts carry `in_test_file=true` so a consumer can drop them wholesale,
as the gold firewall drops test coupling. They are tagged rather than
discarded because the asymmetry is information: SWE-bench splits `patch` from
`test_patch`, so **gold never touches tests** and a candidate that does has
widened its scope.

**This is an open decision, not a settled one.** The profiles should probably
agree with each other; changing them moves tree fingerprints and invalidates
caches, so it is deliberately not done here.

---

## What `passes` is for

Every other kind describes what code *touches* or *calls*. None describes what
a value *is*, and that hole had a measurable cost: gold's patch on
django-14434 produced a relational delta of **zero** while the candidate's
produced three rows — not because gold's patch was cosmetic, but because it
changed the value handed to a call and nothing could express that.

`passes` resolves each argument one assignment step back and reports the shape
of the expression that produced it. Same instance, with the kind in place:

```
base       _create_unique_sql -> _index_columns arg0   Call:Table
           _create_index_sql  -> _index_columns arg0   Attribute:db_table
gold       _create_unique_sql -> _index_columns arg0   Attribute:db_table
candidate  _create_unique_sql -> _index_columns arg0   Call:Table
```

The **base** rows state the bug: two callers of `_index_columns` disagree
about argument 0. Gold makes them agree, at five call sites. The candidate
leaves the disagreement and absorbs it downstream.

Gold went from 0 changed relational facts to 5.

`mayflow.ql` asks where a *parameter ends up* and misses this twice over — in
base the argument is a locally constructed `Table`, which is no parameter, and
in gold it is an attribute read off `model`, which local flow will not cross.
`passes` asks the opposite question: given an argument, what produced it.

---

## `relations` is not a delta

The strongest evidence on django-14434 is still not a difference. It lives in
the **base** arm — in how the symbol gold changed relates to the symbol the
candidate changed, before either patch touched anything:

```
gold:_create_unique_sql  --calls-->  candidate:_index_columns  [calltype=CallTypeNormalMethod]
gold:_create_unique_sql  --passes-->  candidate:_index_columns  [argindex=0, origin=Call:Table]
gold:_create_unique_sql  --controls-->  candidate:_index_columns  [guardsense=true]
gold:_create_unique_sql  --may_flow_to-->  candidate:_index_columns  [argindex=1, parameter=columns]
candidate:_index_columns  --statically_reachable_from-->  gold:_create_unique_sql  [distance=1]
```

Next to the checker's hand-written counterexample — *"the fix was applied to
the callee rather than the caller"* — those rows are the same finding, derived.

The report states relations and stops. An earlier version ended with a chosen
sentence naming which arm fixed the callee; it was accurate on the instances
it had been read against, and it put an interpretation in the evidence layer,
which is Stage 6's job.

The report also prints the blast radius:

```
gold       _create_unique_sql   4 direct, 18 within depth 3
candidate  _index_columns       3 direct, 19 within depth 3
    <- BaseDatabaseSchemaEditor._create_index_sql
    <- BaseDatabaseSchemaEditor._create_unique_sql
    <- postgresql.schema.DatabaseSchemaEditor._index_columns
```

`_index_columns` has a caller gold's fix never touches, and a PostgreSQL
override. The 14434 spec marked its database-execution postconditions as
declared-not-scored coverage gaps; this is the structural reason those
postconditions matter.

The verdict line is derived from **call edges only**. Reachability at depth 3
is too weak to carry it — almost anything in a module reaches almost anything
else, and a verdict built on that fires everywhere.

---

## Caching

```
database_key = tree hash + profile + cli version + query pack hash
query_key    = database key + query pack hash + seed digest
```

Two levels, because a Django database takes minutes and a query takes seconds.
Editing a `.ql` must not rebuild the database.

The tree hash comes from the arm's `input_manifest.json`, so a database is
**content-addressed**, never path-addressed. If the manifest is unreadable the
extractor falls back to the path *and emits a degraded Gap saying so* — a
database keyed by path is exactly the silent mismatch this layer exists to
prevent.

Cost, measured on this hardware: xarray database ~90 s and 72 MB; Django
~5 min and ~700 MB; queries 10–30 s each, so 2–6 min per arm. Three arms per
instance.

---

## The null test

```bash
python -m static_analysis.scripts.selftest_codeql_null pydata__xarray-6461
```

Same source, two directories, **two separate databases**, empty delta
required.

```
copy a: 85 facts, 0 gaps, 0 leak(s), 178s
copy b: 85 facts, 0 gaps, 0 leak(s), 167s
NULL TEST PASSED -- 85 facts, byte-identical from two directories and two databases
```

More necessary here than for LibCST, not less. The structural extractor reads
one file at a time and never learns where the tree sits. CodeQL builds a
database from an absolute source root, records locations against it, and
returns rows whose order is an implementation detail of the evaluator — three
separate chances to leak something that has nothing to do with the code.

The database key is content-addressed, so pointing the test at a copy would
reuse the first database and prove nothing. The tree hash is overridden to
force a genuine second build.

---

## Yield so far — and what would settle it

Measured over two instances, three arms each, ~590 facts. Rows that differed
between base and an arm:

| Instance | gold | candidate |
|---|---|---|
| xarray-6461 | 1 added (`reads getattr`) | 1 added (`reads len`) |
| django-14434 | **0 added, 0 removed** | 3 added (`reads Table`, `isinstance`, `table.table`) |

**Five of the six kinds that produced facts — `calls`, `controls`,
`may_flow_to`, `depends_on`, `statically_reachable_from` — never differed
between arms.** Every delta row was `reads`, and most of those restate a
`branches_on` condition LibCST already printed.

That measurement is what produced `passes`. Gold's delta of zero was not a
property of gold's patch; it was a hole in the vocabulary. With `passes` the
same instance reads:

```
gold:      ~ passes _create_unique_sql -> _index_columns   origin: Call:Table -> Attribute:db_table
           (and four more call sites, same change)
candidate: ~ passes _index_columns -> Columns.__init__     origin: direct Name:table -> IfExp
```

Gold: 0 relational rows before, 5 after. See *What `passes` is for* below.

The rest of the value is still **not** in the delta. It is in the base arm: the 14434
caller/callee finding is a fact about code neither patch touched. That
reframes the layer — relational evidence is context, not difference — and it
is worth knowing before folding any of it into the intent packs.

Two instances is too small. Predictions for the remaining four, written before
running them so the result is falsifiable rather than fitted:

| Instance | Should show | If it does not |
|---|---|---|
| django-12663 | `may_flow_to` naming `Field.get_prep_value` | the kind that has produced nothing so far stays at nothing — cut it |
| sphinx-8035 | candidate's site under a much larger caller set than gold's (188 regressions) | reachability is not measuring blast radius; depth 3 is the wrong bound |
| django-13406 | whether the candidate's 6 symbols form a call chain or are scattered | `relations` only handles one-site-each and needs generalising |
| sympy-17630 | **no** call relation — different subsystem | the depth-3 closure is too loose; a layer that finds a relation everywhere finds nothing |

sympy-17630 is the negative control.

## A finding the reports do not surface yet

`relations` short-circuits when both patches touch the same symbol, so on
xarray-6461 it prints `SAME SITE` and stops. This sits unreported in the base
facts:

```
xarray.core.merge.merge_attrs  ->  where.<lambda#1>   (inbound)
32 callers within depth 3
```

`merge_attrs` is what invokes the lambda, and it passes
`[var.attrs for var in variable_attrs]` — every variable's attributes, as a
list. That is the mechanism behind the checker's counterexample, *"provenance
inferred from position in a type-filtered list."* The same-site case needs its
own report: not how the two sites relate to each other, but what the shared
site relates to.

## Known limits

- **Depth 3, and capped for a reason.** An uncapped closure over Django
  reports most of the ORM for any seed, so both arms become "reachable from
  everything" and the comparison carries no information.
- **`statically_reachable_from`, never `reachable_from`.** A path in the call
  graph CodeQL could model is not proof of execution. Decorators, dynamic
  dispatch, registration and monkey-patching all make the stronger claim
  false.
- **Every relational fact is `possible`, never `definite`.** Syntax is not a
  guess; a resolved call target in a dynamic language is.
- **`resolveCall` is internal API.** Pinned by version in the cache key,
  guarded by the self-check, and the reason the self-check exists.
- **No relation found is not "unrelated".** It is Gap-shaped: the report says
  so rather than printing a clean negative.
