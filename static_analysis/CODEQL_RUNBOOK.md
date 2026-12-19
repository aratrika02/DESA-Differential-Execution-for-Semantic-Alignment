# CodeQL layer — what was added, and how to run it

Companion to `README_STAGE6.md`, which explains *why* the design is the way it
is. This file is the inventory and the runbook.

---

# Part 1 — Every file

16 files: 11 in the query pack, 3 new Python, 2 Python modified, 2 docs.

## The query pack — `static_analysis/codeql/`

Self-contained CodeQL project. Nothing here imports Python code; nothing in
Python imports these except by path.

### `qlpack.yml` (4 lines)

Declares the pack and its one dependency, `codeql/python-all`. The CodeQL CLI
resolves that from the bundle you installed, so there is nothing to download.

### `Sdsl.qll` (181 lines) — the shared library

Every query imports this. Five things live here:

| Definition | Does |
|---|---|
| `external predicate seedSpan(file, lo, hi)` | the symbols each patch changed — supplied per run as `seeds.csv`, never compiled in |
| `external predicate analysedFile(file)` | the files LibCST analysed — supplied per run as `files.csv`, keeps both tools in one universe |
| `anchor(Scope, file, line)` / `seedScope(Scope)` | the join: is this scope's `def` line inside a seed span |
| `callEdge` / `nearCall` | wraps CodeQL's `resolveCall`, and classifies each edge `inbound` / `outbound` / `internal` |
| `pythonBuiltin(name)` / `attrPath(AttrNode)` | labels builtin reads; renders `x.attr` as a stable name |

`resolveCall` is imported from `semmle.python.dataflow.new.internal.DataFlowDispatch`
— internal API. That is a known risk, pinned by version in the cache key and
guarded by `selfcheck.ql`.

### `queries/` — eight `.ql` files

Seven produce facts, one produces none.

| File | Fact kind | Reports |
|---|---|---|
| `calls.ql` (33) | `calls` | resolved call edges with at least one end in a changed symbol, both directions |
| `passes.ql` (135) | `passes` | for each argument of those calls, the expression the value was built from |
| `reads.ql` (50) | `reads` | attribute loads and global-name loads inside changed symbols; each tagged `attribute` / `global` / `builtin` |
| `writes.ql` (43) | `writes` | the same for stores |
| `controls.ql` (40) | `controls` | which calls a changed symbol's guards gate, with `guardsense` (which way the test must go) |
| `mayflow.ql` (44) | `may_flow_to` | a changed symbol's parameters reaching a call argument — one hop, named by callee and argument index |
| `dependson.ql` (29) | `depends_on` | what the changed module imports |
| `reachable.ql` (57) | `statically_reachable_from` | who reaches the changed symbol, depth ≤ 3, shortest distance only |
| `selfcheck.ql` (32) | *none* | database-wide counts: py files, functions, resolved calls, all calls |

**Output shape, uniform across all seven.** Four column names have fixed
meaning; everything else becomes a fact attribute named after its column.

| Column | Meaning |
|---|---|
| `sfile`, `sline` | the subject's anchor — resolved to a qname by the Python side |
| `ofile`, `oline` | the object's anchor, when the object is a definition |
| `oname` | the object as a literal name, when it has no definition site (`self.columns`, `numpy`) |
| anything else | a fact attribute |

A query adds an attribute by adding a column. The Python side needs no change.

**`selfcheck.ql` is the tripwire.** If `resolveCall` moves in a CodeQL upgrade,
`calls.ql` returns zero rows — which looks exactly like a repository whose
changed symbols call nothing. A Python repository has calls in it, so zero
resolved calls means broken resolution, and the extractor refuses to emit
relational facts at all rather than reporting a silent absence.

---

## `static_analysis/extractors/codeql.py` (628 lines) — the extractor

Implements the same `Extractor` protocol as the LibCST extractor:
`capabilities(profile)` declared before running, `run(root, profile)` that
never raises.

One difference: the queries are seeded, so it must be *told* what the patch
changed. Seeds and the span index arrive through the constructor, which leaves
the protocol untouched.

| Piece | Does |
|---|---|
| `SpanIndex` | the naming bridge. `resolve(file, line)` → the innermost LibCST symbol whose span covers that line. `resolve_or_module` falls back to the module for line-1 anchors (`depends_on`). Built by `from_facts(libcst_facts, package_roots)` |
| `looks_like_test(path)` | path heuristic for a repo's own test suite; drives the `in_test_file` tag |
| `find_codeql` / `codeql_version` / `_run` | subprocess plumbing. `_run(..., stdout_only=True)` exists because the JVM's `Picked up JAVA_TOOL_OPTIONS` banner on stderr corrupted the JSON from `bqrs decode` |
| `CodeQLExtractor.capabilities` | `none` when the CLI is missing; `partial` otherwise, always — a static call graph under-approximates Python by construction, so `full` would be a claim the tool cannot support |
| `CodeQLExtractor.run` | the whole flow: check CLI → check seeds → build/reuse database → write the two CSVs → self-check → run each query → aggregate unresolved endpoints into per-file gaps |
| `_database` | build or reuse, keyed by `database_key(tree_hash, profile, cli_version, pack_hash)` |
| `_write_inputs` | writes `seeds.csv` and `files.csv` |
| `_selfcheck` | runs `selfcheck.ql` and refuses the run on an empty call graph |
| `_query_rows` | runs one query, decodes the BQRS, caches by `query_key` |
| `_to_fact` | one result row → one `Fact`, resolving both endpoints through `SpanIndex` |
| `_decode` | `bqrs decode --format=json` → `[{column: value}]`; returns `None` on anything that is not JSON |
| `_tree_hash` | reads the arm's `source_hash` from `input_manifest.json`, so databases are content-addressed. Falls back to the path **and emits a degraded gap saying so** |

**Every failure ends in a Gap, never an exception and never a quiet absence:**

| Situation | Result |
|---|---|
| `codeql` not on PATH | `absent` gap, every kind |
| database build failed | `absent` gap, every kind |
| query failed or timed out | `absent` gap, that kind |
| self-check found no call graph | `absent` gap, every relational kind |
| endpoint matched no LibCST symbol | `degraded` gap on that file, aggregated per file |

---

## `static_analysis/cli.py` (modified) — two new commands

Three additions and two changes to existing behaviour.

| Change | Detail |
|---|---|
| `_changed_symbols(out)` | rewritten. Computes seeds from LibCST **body hashes**, not from `delta.json`, and keeps only **leaf** symbols |
| `cmd_relate` | new `relate` subcommand: runs CodeQL over all three arms, writes three files per arm |
| `cmd_relations` | new `relations` subcommand: reads the **base** arm's facts and reports how gold's site and candidate's site relate to each other |
| `cmd_diff` | now merges `codeql_facts.json` and `codeql_gaps.json` into the same comparison |
| `_detail` | renders relational rows — `+ calls X -> Y [calltype=...]` instead of a bare kind and subject |

**Two subtleties worth knowing, because both were bugs first.**

*Seeds come from body hashes, not from `delta.json`.* Once relational facts
are folded into `diff`, an inbound call fact has the **caller** as its subject.
Seeds read back out of `delta.json` would therefore pick up every caller of
the patch, and grow on every run — each round seeding the next with the
previous round's neighbourhood until radius 1 means nothing.

*Seeds are leaves only.* A class's body contains its methods, so changing one
method marks the class changed, and a class span covers every method in it.
Measured on django-14434: seeding the class alongside its two changed methods
put all ~60 methods of `BaseDatabaseSchemaEditor` in scope and produced 2167
facts for base, against 111 with leaves only.

---

## `static_analysis/scripts/selftest_codeql_null.py` (140 lines)

The null test for relational facts. Copies one arm to two directories, builds
**two separate databases**, and demands an empty delta.

The tree hash is overridden per copy on purpose — the database key is
content-addressed, so without that the second run would reuse the first
database and the test would pass while proving nothing.

## `static_analysis/tests/test_stage6_codeql.py` (273 lines, 24 tests)

Runs in milliseconds, needs no CodeQL. Pins the joins and the failure modes,
not the queries: innermost-symbol resolution, unresolvable endpoints being
counted rather than dropped, line numbers staying out of fact identity,
relational facts being `possible` and never `definite`, missing CLI producing
gaps, and `_decode` refusing non-JSON.

## `static_analysis/README_STAGE6.md` (275 lines)

The design rationale, the measured numbers, and the known limits.

---

## What gets written when you run it

Per arm, under `outputs/static/<instance>/<arm>/`:

| File | Holds |
|---|---|
| `codeql_facts.json` | the relational facts, canonical and sorted |
| `codeql_gaps.json` | what CodeQL could not see |
| `codeql_meta.json` | tool version, seeds used, queries run, capabilities, seconds |

Under `cache/codeql/`:

| Path | Holds |
|---|---|
| `db/db-<key>/` | CodeQL databases, content-addressed |
| `results/<query_key>-<query>.json` | decoded query results |
| `work/db-<key>/` | `seeds.csv`, `files.csv`, `.bqrs` files |
| `logs/` | raw CLI output for every build and every query |

---

# Part 2 — Running it

## Step 0 — one-time: install the CLI

```bash
mkdir -p ~/tools && cd ~/tools
curl -L -o codeql-bundle.tar.gz \
  https://github.com/github/codeql-action/releases/latest/download/codeql-bundle-osx64.tar.gz
tar xzf codeql-bundle.tar.gz && rm codeql-bundle.tar.gz
xattr -dr com.apple.quarantine ~/tools/codeql          # only if macOS blocks it
echo 'export PATH="$HOME/tools/codeql:$PATH"' >> ~/.zshrc && source ~/.zshrc
codeql version
```

Developed against **2.27.0**. A different version is fine — it goes into the
database cache key, so databases rebuild once and then stay stable.

## Step 1 — check nothing is broken

```bash
cd ~/Documents/Rutgers/SnR/SDSL
python -m pytest static_analysis/tests -q      # expect 136 passed
python -m pytest input/tests -q                # unchanged
```

If `relate` can't find the binary, pass it explicitly: `--codeql ~/tools/codeql/codeql`.

## Step 2 — the per-instance sequence

Four commands, in this order. The first two you already run today.

```bash
python -m input.cli          prepare   django__django-14434
python -m static_analysis.cli extract   django__django-14434
python -m static_analysis.cli relate    django__django-14434
python -m static_analysis.cli relations django__django-14434
python -m static_analysis.cli diff      django__django-14434
```

| Command | Does | Cost |
|---|---|---|
| `prepare` | three arms on disk, fingerprinted | seconds if the bare clone is cached |
| `extract` | LibCST structure facts | ~1 min per arm |
| `relate` | builds a CodeQL database per arm, runs 8 queries | **first run:** 2–6 min per arm. Cached: instant |
| `relations` | the base-arm report — how the two sites relate | instant, no CodeQL needed |
| `diff` | both layers merged into one delta | instant |

`relate` depends on `extract` only. `relations` depends on `relate`. `diff`
works with or without the relational facts.

## Step 3 — read the output

`relations` is the one that answers the caller/callee question:

```
   gold changed       ...BaseDatabaseSchemaEditor._create_unique_sql
   candidate changed  ...BaseDatabaseSchemaEditor._index_columns
   changed by both    -

   relations in base between the two arms' changed symbols: 6
       gold:_create_unique_sql  --calls-->  candidate:_index_columns   [calltype=CallTypeNormalMethod]
       gold:_create_unique_sql  --passes-->  candidate:_index_columns  [argindex=0, origin=Call:Table]
       gold:_create_unique_sql  --controls-->  candidate:_index_columns  [guardsense=true]
       gold:_create_unique_sql  --may_flow_to-->  candidate:_index_columns  [argindex=1, parameter=columns]
       candidate:_index_columns  --statically_reachable_from-->  gold:_create_unique_sql  [distance=1]

   direct callers in base:
       gold       _create_unique_sql   4 direct, 18 within depth 3
       candidate  _index_columns       3 direct, 19 within depth 3
           <- BaseDatabaseSchemaEditor._create_index_sql
           <- BaseDatabaseSchemaEditor._create_unique_sql
           <- postgresql.schema.DatabaseSchemaEditor._index_columns
```

Read it as three things:

1. **the relation rows** — how the two fix sites are connected, and on the
   `passes` row, what each was handing over
2. **`changed by both`** — empty here, so the patches landed in different
   places
3. **the caller counts** — blast radius; a candidate sitting under many more
   callers than gold has widened the exposure of the fix

Every token on a relation row comes from a fact. No sentence is selected, so a
fact kind added to the schema prints here without the code being touched.

`diff` shows the relational **delta** — what changed between base and each
arm. Expect it sparse: on django-14434 gold contributes 5 `passes` rows and
the candidate 3 `reads` plus 1 `passes`.

## Step 3b — reading the facts themselves

`codeql_facts.json` is 76 KB for 111 facts, because every row carries a span,
a provenance record and full qualified names. Right storage format, wrong
reading format. Use the viewer:

```bash
python -m static_analysis.scripts.show_facts django__django-14434
python -m static_analysis.scripts.show_facts django__django-14434 --arm candidate --changed
python -m static_analysis.scripts.show_facts django__django-14434 --kind calls
python -m static_analysis.scripts.show_facts django__django-14434 --full
```

| Flag | Does |
|---|---|
| `--arm` | `base` (default), `gold`, `candidate` |
| `--kind` | one of `calls`, `controls`, `may_flow_to`, `statically_reachable_from`, `reads`, `writes`, `depends_on` |
| `--changed` | only facts this arm has that base does not — the arm's relational delta |
| `--full` | do not shorten qualified names |

Every run prints **which symbols that arm changed**, whether or not any
relational fact moved. Without it the arms arrive in different shapes: an arm
with facts names its symbol as the subject of its rows, while an arm whose
relational delta is empty names none, and the reader has to infer where the
patch landed by cross-referencing names against the call map. That asymmetry
turns a comparison of two patches into a comparison of two presentations.

It groups by subject, lifts the shared module prefix out and states it once,
and marks facts absent from base with `+`. It only ever removes a prefix
shared by **every** name on screen: `_index_columns` exists in both
`backends.base.schema` and `backends.postgresql.schema` in this very fact set,
and a display that collapsed those would invent an agreement that is not there.

## Step 4 — the null test, when the queries change

```bash
python -m static_analysis.scripts.selftest_codeql_null pydata__xarray-6461
```

Two databases, one source, empty delta required. Takes ~6 minutes because it
deliberately builds both databases from scratch. Run it after editing any
`.ql`, not on every run.

---

## Practical notes

**Disk.** ~70 MB per xarray arm, ~700 MB per Django arm, three arms each.
Budget a few GB for all six instances. Databases live in `cache/codeql/db/`
and are safe to delete — they rebuild.

**Re-running after a query edit.** Query results are cached by
`query_key`, which includes the pack hash, so editing a `.ql` invalidates
results automatically **without** rebuilding databases. That split is the
whole point of the two-level key.

```bash
rm -rf cache/codeql/results        # force queries to re-run
rm -rf cache/codeql/db             # force databases to rebuild (slow)
```

**Running without CodeQL installed.** Nothing breaks. `relate` writes an
`absent` gap for every kind and says so on stderr; `diff` and the LibCST layer
are unaffected.

**When something looks wrong.** `cache/codeql/logs/` has the raw CLI output
for every database build and every query, named by database key and query.

**The remaining instances.**

```bash
for i in django__django-12663 django__django-13406 \
         sympy__sympy-17630 sphinx-doc__sphinx-8035; do
  python -m static_analysis.cli extract   "$i"
  python -m static_analysis.cli relate    "$i"
  python -m static_analysis.cli relations "$i"
done
```

Roughly an hour, mostly database builds. What to look for in each is in the
prediction table at the end of `README_STAGE6.md`.
