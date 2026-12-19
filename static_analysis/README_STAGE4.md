# Stage 4 — LibCST extractor

The first real analyser. Reads Python structure without running it.

## What it emits

| Fact kind | Attrs | Answers |
|---|---|---|
| `defines` | params, defaults, decorators, `semantic_body_hash`, `source_body_hash` | Q1: which functions changed? |
| `branches_on` | condition (normalised), operators | Q4: did a new guard appear? |
| `raises` | exception type | New error path? |
| `catches` | caught types, `is_bare` | Wider error swallowing? |

Plus `adds_file` / `removes_file`, straight from the file listings — no parsing.

## The two body hashes

```
semantic_body_hash   comments, docstrings, formatting, line numbers stripped
source_body_hash     the source as written
```

| Both changed | Real code change |
| Only `source` | Comment or docstring only |
| Neither | Untouched |

Gold patches often carry a comment explaining the fix — a direct intent hint
the candidate will not have. One hash cannot tell that from a logic change.
Two can, so the CLI flags it as an INTENT LEAK RISK.

The semantic hash uses Python's `ast` with `include_attributes=False`, so it
ignores formatting and positions by construction. Docstrings are stripped
explicitly because `ast` keeps them as ordinary string statements.

## Qualified names

Computed from the file path plus enclosing scopes:

```
django/db/backends/base/schema.py + class BaseDatabaseSchemaEditor
                                  + method _create_unique_sql
-> django.db.backends.base.schema.BaseDatabaseSchemaEditor._create_unique_sql
```

Not from libcst's `FullyQualifiedNameProvider` — that resolves *imported*
names ("what does `Table` in this file refer to?"), a harder problem handed to
CodeQL later. For naming a definition by itself, path-plus-scope is exact,
fast, and does not vary with libcst version.

`src/` layouts are handled: `src/requests/api.py` names `requests.api`, the
name you would actually import. The span still records the real path.

## Running it

```bash
python -m static_analysis.cli extract django__django-14434
python -m static_analysis.cli changed django__django-14434
```

`extract` writes per-arm fact files under `outputs/static/<instance>/`.
Cached by evidence key (tree + profile + tool version), so re-running is free.

`changed` is the one that matters — it answers **Q2: did gold and candidate
fix the same place?**

## Why Q2 needs symbols, not files

On `django__django-14434` both patches land in `schema.py`. File-level
comparison cannot separate them:

```
FILE level:    gold -> schema.py   candidate -> schema.py     (identical)

SYMBOL level:  gold      -> Editor._create_unique_sql
               candidate -> Editor._index_columns
               -> DISJOINT
```

The CLI reports **innermost** changed symbols. A class's body contains its
methods, so changing a method also changes the class — reporting containers
would make every comparison overlap.

## Gaps

| Situation | Severity | Reason |
|---|---|---|
| File will not parse | `absent` | Run continues; other files unaffected |
| `.pyx` / `.c` present | `absent` | No Python analyser can read these; chains END |
| `package_roots` match nothing | `absent` | Names the bad profile fields |

That last one exists because of a real failure: on `psf/requests` the package
moved to `src/requests`, `package_roots: [requests]` matched nothing, and the
extractor returned 0 facts while reporting success. Now it says so.

## Tests

```bash
python -m pytest static_analysis/tests -q     # 56
python -m pytest input/tests static_analysis/tests -q   # 91
```
