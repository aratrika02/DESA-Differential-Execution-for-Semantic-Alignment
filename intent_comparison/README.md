# Issue-grounded intent comparison

This package is separate from `intent/`. It does not rebuild evidence packs or
change independent intent extraction.

The comparator (current prompt: `issue-intent-alignment-v7`) checks the full
behavioral state space implied by an issue.
For changes to existing options or APIs, absence/OFF, ordinary ON behavior, and
new explicit-value behavior are all material unless the issue requests a
breaking change. A patch that implements the new mode while breaking the
default mode is therefore not classified as fully aligned.

It also traces the issue's causal chain instead of treating the final traceback
line as the root cause. A patch at an upstream contract and a workaround at the
exception site are compared by behavior, not by proximity to the exception.

It compares the saved anonymous A/B intent narratives with the SWE-bench
Verified `problem_statement`. The model judges A and B anonymously; only after
its JSON is validated does the script read `key.json` and translate the verdict
to:

- `both_aligned`
- `gold_more_aligned`
- `candidate_more_aligned`
- `neither_aligned`
- `uncertain`

The output also contains a separate alignment rating and grounded evidence for
each arm.

## Prompt versions

| Version | Change |
|---|---|
| v3 | Earlier issue-grounded prompt (batch 01) |
| v4 | Behavioral state space (absent / ON / new value), causal chain instead of the last traceback line, contiguous quotes (batches 02–04) |
| v5 | Map the issue and its traceback onto each arm; separate an actual *failure* from a *verification gap*; judge both arms by the same standard |
| v6 | If the texts can't settle a question, rate that arm `uncertain` rather than deliberating further |
| v7 | Tie rule: `both_aligned` when no material state separates the arms, including when both are `partially_aligned` (current) |

v8 and v9 (judging collateral changes) were tried and reverted; their results are in
`outputs/baselines/v8/` and `v9/`.

## 1. Cache issue text and hints

The original input cache intentionally excludes `hints_text`. This command
creates a separate cache containing only `instance_id`, `problem_statement`,
and `hints_text`. It never stores patches, test patches, or test outcomes.

```bash
.venv/bin/python -m intent_comparison.cli cache-issues \
  django__django-12663 \
  django__django-13406 \
  django__django-14434 \
  pydata__xarray-6461 \
  sphinx-doc__sphinx-8035
```

This step requires the `datasets` dependency and network access the first time.

## 2. Inspect one exact prompt (optional)

```bash
.venv/bin/python -m intent_comparison.cli prompt \
  pydata__xarray-6461 \
  --model z-ai/glm-5.3 \
  --reasoning high
```

## 3. Run one instance

```bash
export OPENROUTER_API_KEY="..."

.venv/bin/python -m intent_comparison.cli compare \
  pydata__xarray-6461 \
  --provider openrouter \
  --model z-ai/glm-5.3 \
  --reasoning high
```

The default completion budget is 65,536 tokens. For reasoning models this
budget includes hidden reasoning as well as the final JSON. Empty completions
and responses truncated with `finish_reason=length` are rejected and are not
cached; if a model still exhausts the budget, retry with a larger
`--max-tokens` value.

The OpenRouter request uses JSON response mode. A narrow schema normalizer
repairs only unambiguous evidence-key slips such as `planation` in place of
`explanation`; it does not alter ratings, evidence text, or verdicts.

The prompt requires each quote to be one contiguous excerpt from its named
source and explicitly forbids quoting an intent's comments as issue text.
When JSON passes schema validation but contains ungrounded excerpts, `compare`
automatically makes **at most one additional LLM call** to repair all bad quotes.
That request receives only the invalid fields, their explanations, and their
permitted sources. The response can edit only those quotation fields, and every
replacement must occur exactly in its source. Ratings, explanations, verdict,
confidence, valid evidence, and arm identities cannot be changed by this step.
If the source cannot support the claim, the repair should return null and the
comparison remains rejected. Exact matching verifies quotation provenance; it
does not independently prove the model's behavioral judgment correct.

Use `--no-quote-repair` to disable the extra call. No repair calls run in the
background: they occur only inside a user-started `compare` command. Primary and
repair responses are cached separately. Bumping the prompt version intentionally
prevents new comparisons from silently reusing judgments made with an older prompt.

The original response and a before/after audit are saved in
`quotation_repair` in a repaired alignment. The raw `invalid_*.json` is preserved
as the original failed response; its continued presence does not mean the
audited repair failed. A comparison that still fails validation exits with
status 1. Before any rerun, the old alignment is moved to `superseded/` so it
cannot appear as the latest success. `table` reports missing requested results.

By default, the comparator uses intents extracted with the same model and
reasoning setting. If the extraction model differs, specify it explicitly:

```bash
  --intent-model z-ai/glm-5.3 --intent-reasoning high
```

The primary run uses only `problem_statement`. This is deliberate: SWE-bench
`hints_text` can contain proposed fixes or near-verbatim solution code. Use
`--include-hints` only for a separately saved supplemental run:

```bash
.venv/bin/python -m intent_comparison.cli compare \
  pydata__xarray-6461 \
  --provider openrouter \
  --model z-ai/glm-5.3 \
  --reasoning high \
  --include-hints
```

Comparing the `_problem_only` and `_with_hints` outputs measures whether hints
change the verdict instead of silently allowing them to control the primary
score.

Results are written under:

```text
outputs/intent_comparison/<instance_id>/alignment_<model>_<reasoning>.json
```

The filename ends in `_with_hints` or `_problem_only`, so an ablation run does
not overwrite the main result. Evidence excerpts are rejected unless they are
traceable to the corresponding source. Exact excerpts are preferred; validation
also tolerates normalized whitespace, omitted static-analysis evidence IDs, and
case-only differences, plus explicit ellipses whose remaining fragments occur
in source order. Long commit/object hashes are treated as metadata, so a typo in
a hash does not invalidate an otherwise grounded quotation.

To validate a saved judgment without a model call, specify the prompt version
that originally produced it (not necessarily the current version):

```bash
.venv/bin/python -m intent_comparison.cli validate-saved \
  django__django-14349 \
  outputs/intent_comparison/django__django-14349/invalid_z-ai_glm-5.3_high_problem_only.json \
  --model z-ai/glm-5.3 --reasoning high \
  --source-prompt-version issue-intent-alignment-v3
```

For invalid quotes, use `--repairs PATH` with a reviewed replacement JSON file.
It must bind the original file's SHA-256, the issue/intent input hashes, and the
original prompt version, and contain `replacements` entries with `path`,
`original`, and `replacement`. Replacements must be exact contiguous excerpts
from the proper source and cover only the invalid fields. Changed responses or
inputs invalidate the review. The resulting alignment records the source hash,
original judgment, individual edits, review hash, and original prompt version.
`validate-saved` never invokes an LLM. Current reviewed snapshots and corrections
are retained under each instance's `review_history/` directory; raw model
outputs are not edited in place.

## 4. Print a compact result table

```bash
.venv/bin/python -m intent_comparison.cli table \
  django__django-12663 django__django-13406 django__django-14434 \
  pydata__xarray-6461 sphinx-doc__sphinx-8035
```

## 5. Compile intents and alignment results

Build one CSV containing the instance ID, the extracted gold and candidate
intents, the translated alignment verdict, and the alignment reasoning:

```bash
.venv/bin/python -m intent_comparison.compile_results
```

The script writes `outputs/intent_alignment_compiled.csv`. It matches the exact
A/B intent extraction used by each alignment file via the recorded SHA-256,
then reads `key.json` to map the anonymous arms to gold and candidate. Use
`--format json` for `outputs/intent_alignment_compiled.json`, or `--output PATH`
to choose another destination.

To compile only one batch, pass its instance-ID file:

```bash
.venv/bin/python -m intent_comparison.compile_results \
  --batch seeds/batch_01_intent.txt
```

This writes `outputs/intent_alignment_compiled_batch_01_intent.csv`. Batch files
contain one instance ID per line; blank lines and `#` comments are ignored. The
command fails with a list of missing instances if any batch member has no saved
alignment, rather than producing an incomplete table silently.
