# Scope analysis

Stage 0 repairs and normalises the evidence that later scope-analysis stages
will consume.  It contains no instance-specific rules.

## Run Stage 0

Prepare the three source arms first, then regenerate LibCST facts so the new
definition identities and facet hashes are present:

```bash
python -m input.cli prepare INSTANCE_ID
python -m static_analysis.cli extract INSTANCE_ID --force
python -m scope_analysis.cli stage0 INSTANCE_ID
```

`extract --force` automatically writes the Stage 0 manifests after a complete
three-arm extraction, so the explicit `scope_analysis` command is useful when
you want to rebuild only the derived manifests.

To add independent relational evidence, run:

```bash
python -m static_analysis.cli relate INSTANCE_ID
python -m static_analysis.cli diff INSTANCE_ID
python -m scope_analysis.cli stage0 INSTANCE_ID
```

`relate` analyses base↔gold and base↔candidate separately.  It refreshes the
Stage 0 manifests automatically after CodeQL finishes.

## Readable logs

The console output of `extract`, `relate` and `diff` is easier to read than
the JSON.  `run` shows it live and also saves it, ending with a plain-text
Stage 0 section:

```bash
python -m scope_analysis.cli run pydata__xarray-6461            # one or more ids
python -m scope_analysis.cli run --all                          # every prepared instance
python -m scope_analysis.cli run django__django-16032 --steps diff   # only re-print the delta
```

Logs go to `logs/scope/<instance>/<YYYYmmdd-HHMMSS>.log`, with a copy at
`latest.log`.  Each starts with the code commit it ran on.  A failing step is
recorded and the later steps are skipped.

```bash
python -m scope_analysis.cli logs pydata__xarray-6461           # latest saved log
python -m scope_analysis.cli logs pydata__xarray-6461 --list    # all saved runs
python -m scope_analysis.cli report pydata__xarray-6461 --top 50   # Stage 0 only, from saved output
```

`report` re-renders the Stage 0 section in seconds without re-running anything.
In it, `~ + - d f` mark modified, added, removed, documentation-only and
formatting-only definitions; affected symbols are listed production callers
first, then upstream symbols by distance, then tests.

## Outputs (schema version 2)

Each patch arm receives:

```text
outputs/static/INSTANCE_ID/gold/stage0_scope.json
outputs/static/INSTANCE_ID/candidate/stage0_scope.json
```

The manifest keeps four things apart: what was edited, what may be affected,
what the edit merely uses, and what could not be determined.

- `file_changes`: the complete Git footprint, including skipped and non-Python
  files.  Each record has `role` (package-root aware: `production_source`,
  `test`, `reproduction_scenario`, `auxiliary_script`, `documentation`,
  `configuration_or_build`, `other`), `hunks`, `libcst_status` (what LibCST
  actually produced, e.g. `parse_failed`) and `codeql_status` (`seeded`,
  `not_seeded`, `not_run`, `stale_layout`, `stale_seeds`, `unavailable`).
  Untracked OS/interpreter noise (`.DS_Store`, `__pycache__`, `*.pyc`) is
  dropped and listed in `coverage.ignored_untracked_files`.
- `edit_sites`: one per changed definition (spans include decorators), plus
  `file_scope` sites for every changed line outside a changed definition.
  Lines are mapped one at a time, so a module-level line next to a changed
  function is never absorbed by it.  File-scope sites carry `edit_nature`
  (`code`, `documentation`, `whitespace`, `non_python`, ...) and
  `statement_kinds` (`import`, `assignment`, `comment`, ...).
- `edited_symbols`, `documentation_only_symbols`, `formatting_only_symbols`.
  A body whose structural hash cannot be computed but whose text changed is
  `modified` with facet `unparseable_body` (never silently "formatting").
- `affected_symbols`: callers and functions the edit is statically reachable
  from -- unchanged code the edit may influence.  Each record has
  `connected_to_stable_ids`, `identity_resolution`, `sides` (`base`/`arm`),
  `file` and `role` (`production_source`, `test`, ...).  Callers carry
  `call_form`: `named` (the caller's code calls the edited function -- or, for
  a constructor, a class that inherits it -- by name), `indirect` (only
  through a variable or parameter holding a function, e.g. a callback; a
  CodeQL guess), `implicit` (protocol methods such as `__call__`).  Upstream
  records carry `reached_through`: `named_calls`, `indirect_calls_only`
  (weak: everything above rests on that guess) or `mixed`.
  `coverage.affected_by_role` and `coverage.affected_by_call_form` summarise
  both.
- `downstream_dependencies`: callees, calls guarded by the edit's conditions,
  and argument-flow targets -- code the edit uses, not code it affects.
- `changed_artifacts`: every non-production file.  Tests, reproductions and
  auxiliary scripts are labelled `not_executed`; reproductions are
  `author_claim_not_observed_behavior`.
- `seed_manifest`: exact side-specific spans -- the same function
  (`static_analysis.changes.seed_span`) produces the spans `relate` sends to
  CodeQL.
- `coverage`: counts, `codeql_status`, per-line mapping statistics
  (`changed_lines.unmapped` must be 0) and explicit `gaps`
  (`module_level_edit_not_seeded`, `libcst_parse_failed`, `unparseable_body`,
  `codeql_stale_layout`, `attribute_users_not_traced`, ...).
  `attribute_users_not_traced` is reported for every edited property accessor
  and class body: code reads and assigns those as attributes, which the call
  graph does not record, so their affected count is a lower bound and 0 means
  "not traced", not "none".

CodeQL facts are used only when both `gold/base_codeql_meta.json` and
`gold/codeql_meta.json` (likewise for candidate) carry `pair` and their
`seed_spans` equal the current Stage 0 seeds.  Anything else is reported as a
gap and contributes nothing.

## Validation on a machine with CodeQL

The LibCST extractor version now includes a hash of its own source, so the
next `extract` re-extracts automatically.  Then:

```bash
for id in django__django-14349 django__django-16032 django__django-13406 \
          django__django-14434 django__django-11333 sphinx-doc__sphinx-8035; do
  python -m static_analysis.cli extract $id
  python -m static_analysis.cli relate $id
  python -m static_analysis.cli diff $id
done
python -m pytest scope_analysis/tests static_analysis/tests intent/tests -q
```

Check in each `stage0_scope.json`: `coverage.codeql_status == "available"`,
`coverage.changed_lines.unmapped == 0`, and that django-13406 gold (a
setter-only change) seeds only the setter span.


## Stage 1: the scope the issue requires

Stage 1 describes what the issue asks for and where that behaviour lives in
the base commit, from the problem statement and the unpatched repository only.
It never reads either patch, either patched tree or their outputs, test patches,
FAIL_TO_PASS/PASS_TO_PASS or results; a runtime firewall enforces this (below).

One-off setup (copies issue text only into `cache/scope/issues.jsonl`):

```bash
python -m scope_analysis.cli issues-cache
```

Run everything for one or more instances (saves `logs/scope/<id>/stage1-*.log`
and `stage1_latest.log`):

```bash
python -m scope_analysis.cli stage1 django__django-13406
python -m scope_analysis.cli stage1 django__django-13406 --with-codeql
```

Steps, also runnable on their own:

| Command | Output | Model? |
|---|---|---|
| `retrieve-issue` | `retrieval.json`: mined identifiers, resolved base symbols, up to 40 candidates with reasons and source | no |
| `issue-spec` | `issue_spec.json`: requirements, triggers, expected outcomes, preservation, named components, ambiguities, each with verbatim quotes | yes |
| `ground-issue` | `issue_grounding.json`: each item mapped to retrieved candidates with role, relationship and confidence | yes |
| `expected-scope` | `expected_scope.json`: the compiled reference used to judge both patches | no |

All outputs are in `outputs/scope/<id>/`, with `stage1_meta.json` (per-step
provenance and timestamps) and `firewall_audit.json` (every project file read).

Model options: `--model` (default `anthropic/claude-sonnet-4.5`, OpenRouter),
`--reasoning high`, `--max-tokens`, `--force-llm` (ignore the response cache),
`--refreeze` (re-extract a frozen spec/grounding). `OPENROUTER_API_KEY` must be set.

Guarantees, checked by code:

- **Firewall.** A Python audit hook allows only the base tree, base LibCST
  facts, Stage 1's own outputs and caches, profiles and source code inside the
  project. Opening `work/<id>/gold|candidate`, `input_manifest.json`,
  `outputs/static/<id>/gold|candidate`, patch-seeded `base/codeql_*` or the
  dataset cache (which holds gold patches) raises immediately.
- **Quotes.** Every quote must occur verbatim in the problem statement
  (whitespace normalised). One repair round; anything still failing goes to
  `rejected` with its reason.
- **Closed-set grounding.** Mappings may name only retrieved candidates. The
  model says `possible` or `weak`, or leaves an item unresolved. Only code
  assigns `definite`, and only to a `symptom_site` the issue's own traceback
  passes through (a frame resolves to it, or a quoted traceback line occurs
  only there). `named_in_issue` separately marks symbols the issue names
  exactly; it does not raise confidence. Every mapping and scope entry carries
  `definition_role`, so a property's getter and setter are told apart.
- **Frozen inputs.** The spec is reused unless the issue text, prompt or model
  changes; grounding is reused unless the spec, retrieval, prompt or model
  changes. Output files hold no timestamps, so equal inputs give byte-identical
  files.
- **Leakage test.** Swapping, removing or changing the patches leaves every
  prompt and every Stage 1 output byte-identical
  (`scope_analysis/tests/test_stage1_grounding.py`).

`expected_scope.json` says where behaviour lives (`likely_implementation_locations`,
`allowed_supporting_scope`, `required_surfaces`, `protected_scope`,
`symptom_sites`, `alternative_implementation_locations`), never what a patch
must edit. `conditional_changes` lists locations mapped both as somewhere to
implement the change and as protected: they may change for the linked `TRIG-*`
items and must keep the linked preservation items otherwise (`trigger_clear`
is false, and the note says so, when no trigger item is linked).

Traceback frames are resolved by file + function name + the quoted source line under the frame (line numbers are ignored: the reporter's version rarely matches the base), so a frame in a common method such as `get_prep_value` still pins one definition instead of being dropped as ambiguous.

Retrieval signals beyond name matches: `in_title` (the name is in the issue's
first line), `variable_class_hint` (members of a class the issue refers to via
a variable named after it, e.g. `queryset.query` -> `QuerySet`),
`structural_reference` (methods called through `self` and same-module classes
used by a strong candidate, plus methods it calls on any other object when only
one definition in the code base has that name, e.g. `clone.query.set_empty()`
-> `Query.set_empty`; a CodeQL-free stand-in for callees), `structural_parent`
(parent classes, depth <= 3, of a strong class candidate; 0.9) and
`structural_inherited` (a method such a class runs without defining it, when
the issue's prose uses its name -- "reduced" -> `reduce` -- following
`super().name()` one definition up; 1.0). Names found
only in the field declarations of a class the reporter wrote for their example
are halved and never become context classes. Dotted package paths
(`django.db`) do not resolve to members, and dunder overrides (`__str__`) are
expanded only into context classes, plus at most two others.

## Stage 2: the observed scope of each patch

```
python -m scope_analysis.cli stage2 django__django-13406
python -m scope_analysis.cli patch-profile django__django-13406 --arm gold
```

Each arm is profiled on its own by the same arm-blind function
(`stage2/profile.py: profile_patch`) inside its own firewall: it may read the
base tree, its own patched tree and its own Stage 0 evidence, and nothing
else -- not the other patch, not the issue, not Stage 1's outputs. (Stage 1's
firewall in turn refuses `outputs/scope/<id>/gold|candidate`.) No new CodeQL
queries; edited definitions are read with Python's `ast`, and Stage 0 supplies
the footprint and the CodeQL call graph.

Outputs: `outputs/scope/<id>/<arm>/scope_profile.json` (+ `firewall_audit.json`),
`outputs/scope/<id>/stage2_meta.json`, and logs
`logs/scope/<id>/stage2-<time>.log` / `stage2_latest.log`.

| Section | Content |
|---|---|
| `edit_footprint` | Stage 0's edit sites (same `stable_id` + `definition_role` as Stage 1), with placement (module, container, container kind); added definitions also get `referenced_from` (name-based) |
| `contract_changes` | parameters (kind, order, defaults, annotations), return annotation, decorators, sync/async, class bases/keywords, class-level settings down to dict keys, role and descriptor changes (property <-> class attribute), module constants, `__all__`. All `definite` (syntax) |
| `change_conditions` | per edited definition: `new_condition` (every changed effect sits under a condition the patch added or removed), `existing_condition`, `unconditional` (some changed effect runs whatever the conditions, or nothing captured the change -- conservative), `nested_only`, `non_behavioural`, `new_definition`, `removed_definition`, `class_definition`, `module_level`, `artifact`, `undetermined` |
| `behavioral_effects` | effects added/removed per site: attribute writes/mutations/deletes (owner `definite` for `self.x` in a method, else `weak`), local assignments, calls, returns/yields (coarse shape), raises, catches, asserts; each with its guards |
| `state_changes` | changed attribute slots (`Owner.attribute`) and unchanged code that reads/writes them (`definite` same class, `possible` subclass/base or the writer's class, `weak` name only) |
| `control_changes` | conditions added/removed and the effects each controls |
| `return_and_exception_changes`, `dependency_changes` | return/yield/raise/catch effects; calls added/removed; imports |
| `exposure_surface` | callers, upstream (depth <= 3), callees (Stage 0 CodeQL); `name_callers` (unchanged code calling `.name(` when exactly one definition has that name -- calls CodeQL cannot resolve); overrides/overridden_by (class bases); `inherited_by` (subclasses that run the edited method: they do not define it, or their version calls `super().name()`); users of edited properties and class settings (name-based, closing Stage 0's `attribute_users_not_traced`); public surfaces; a `breadth` summary |
| `skipped_implementations` | a new `super(Ancestor, self).name()` call inside class C skips every class from C's parent up to Ancestor that defines `name`; their behaviour no longer runs for C (first-base path; stops at an ambiguous class name) |
| `changed_artifacts`, `claims` | tests/scripts/docs (not executed); comments the patch wrote, as claimed intent only |
| `coverage` | Stage 0 and Stage 2 gaps (dynamic attribute names, unlocated definitions, missing call graph); a missing fact is not proof of no effect |

Details worth knowing when reading a profile: an inline `a if c else b` is a
condition like an `if` statement; an existing effect that the patch keeps but
now runs only under a new condition (`return attrs[1]` ->
`return attrs[1] if len(attrs) > 1 else {}`) counts as `new_condition`, not as
a removed unguarded effect. A slot change carries `previously_written_here`
when the base version of the same definition already wrote that attribute, and
a resolved slot carries `exists_in_base` (false = the patch introduces a new
attribute). An owner-unknown write (`clone.combined_queries = ...`) whose
attribute unchanged base code already sets as `self.combined_queries` is
marked `exists_in_base: true` with `owner_by_name` -- not new state. Owner-unknown writes through a plain local (`clone._fields`) fold
into the writer class's known slot as owner `possible`; writes through a dotted
path (`clone.query._fields`) never do. Overrides follow the class hierarchy up
to 3 levels in each direction; `ClassName.attr` access counts as a definite use
of the owner's attribute. Changes hidden behind a local rename
(`name = t.table if isinstance(t, Table) else t`) are classed conservatively as
`unconditional`, since telling them apart needs data-flow analysis.

Guarantees (`scope_analysis/tests/test_stage2.py`): the same patch labelled
gold or candidate gives a byte-identical profile; removing the other arm does
not change a profile; an identical copy gives an empty profile; inserting blank
lines above the edits changes nothing but line numbers; both firewalls refuse
what they should. Stage 2 produces no drift verdict.

## Stage 3: scope alignment between the issue and each patch

```
python -m scope_analysis.cli stage3 django__django-13406
python -m scope_analysis.cli stage3 django__django-13406 --mode deterministic
```

One verdict per instance: `both_aligned`, `gold_more_aligned`,
`candidate_more_aligned` (three verdicts, as in the intent analyser). Scope only -- where a patch
changes things and how widely, against what the issue asks for. How a change
computes its result at the same location is left to the intent analyser.

1. **Summaries** (`<arm>/scope_summary.json`, one per patch, own firewall: Stage 1
   outputs + that patch's Stage 2 profile only). The issue scope lists Stage 1's
   locations L1..Ln with roles, items, conditional-change notes and alternatives.
   Every behavioural edit of the patch gets a placement: `in_scope`,
   `in_scope_nested`, `new_code_supporting` / `new_code_unlinked` (judged by its
   users), `connected` (call -- from CodeQL or, for a uniquely named method,
   by name -- shared state, hierarchy incl. a method a listed class inherits,
   member of an in-scope class -- definite/possible evidence), `outside_but_issue_linked` (weak links,
   named in the issue, or retrieved but unmapped: Stage 1 likely missed it),
   `outside_unlinked`, or `file_level`. Each edit also lists the issue names
   its own changed code uses (strong identifiers from the issue that the
   requirement/trigger statements also use, e.g. `private-members`), and an
   edit that calls new code gets a `calls_new_code` link to it -- so the judge
   can tell supporting code from extra scope.
2. **Judge** (`scope_alignment.json`, firewall: the two summaries only). GLM
   (`--model z-ai/glm-5.3 --reasoning high --max-tokens 65536` by default) sees the issue scope and
   the patches as anonymous A and B -- no arm names, no comments the patches
   wrote, no added scripts or tests. It is asked twice, in both orders; the two
   answers are scored from gold's side (gold clear +2, gold slight +1,
   both_aligned 0, candidate slight -1, candidate clear -2) and averaged, so a
   position bias cancels out. Any lean decides: an average above 0 ->
   `gold_more_aligned`, below 0 -> `candidate_more_aligned`, exactly 0 (a tie,
   or +1/-1 cancelling) -> `both_aligned`; the margin is `clear` at +-1.5 or
   more, else `slight` (e.g. +1/+1 or +1/0). A real split
   (one ordering clear for one patch, the other leaning to the other) is
   flagged and settled by a third call that sees both reviews and checks them
   against the evidence (patch order fixed per issue by a hash). The
   agreement (`agree`, `same_direction`, `opposite_slight`,
   `opposite_adjudicated`, ...) is saved with the verdict. Every cited ID is
   checked; one repair round, then one fresh attempt; if an ordering still
   fails, the other decides alone (`single_answer`).
   When no patch edits a listed location the judge is still asked, and told
   the issue scope is a weak reference.
3. **Rule verdict** (saved beside the judge's, never decides): coverage over
   REQ items (an in-scope edit at a location serving it, an alternative, or a
   call, inheritance or class-membership link to one); extra scope from
   definite/possible evidence only (unlinked edits and new code 1.0; new
   attributes, removed conditions, always-on changes to protected-only code,
   skipped parent implementations 0.5); `both_aligned` when both
   patches change the same locations with equal extra scope (they differ in
   how, not where -- the same scope). A smaller non-zero extra-scope difference picks the
   patch with less (slight), as in the judge. No listed location edited, or a
   missing call graph, is noted in the reason, never a separate verdict.

`--mode deterministic` skips the model and reports the rule verdict.
Tests: `scope_analysis/tests/test_stage3.py` (placements, rules, judge
validation and both-order consistency, packet anonymity, firewalls, and that
a candidate's summary does not change when the gold patch does).

## Batches: Stages 0-3 over a seeds file

```
python -m scope_analysis.cli batch seeds/batch_01_intent.txt --dry-run   # show the plan
python -m scope_analysis.cli batch seeds/batch_01_intent.txt             # run it
python -m scope_analysis.cli batch seeds/batch_01_intent.txt --resume    # continue after a stop
python -m scope_analysis.cli batch seeds/batch_01_intent.txt --stages 3  # only Stage 3 again
```

Each instance runs Stage 0 (`run`: extract, relate, diff; then `stage0`),
Stage 1, Stage 2 and Stage 3 in order, with the same commands and per-stage
logs as a single run. A stage counts as done only if it exits cleanly AND
writes its output file; a failed stage skips that instance's later stages and
the batch moves on. `--resume` skips an instance-stage this batch already
finished whose output is unchanged; once a stage re-runs, the later ones do too.

Per batch (named after the file): `outputs/batches/<name>/status.json`,
`summary.md` and `summary.csv` (stage status, CodeQL status, edit sites,
grounded issue items, verdict, rule verdict, both judge orderings, and
checks such as unmapped changed lines, rejected Stage 1 items, judge/rule
disagreement), and the full console log in `logs/scope/batches/`.
