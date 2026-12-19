# Intent layer

Turns the static evidence layer's output into a prompt, and calls a model.

## Files

| File | Does |
|---|---|
| `pack.py` | Assembles a lossless anonymised evidence pack per arm |
| `prompt.py` | Independent intent prompt plus the legacy joint-comparison prompt |
| `llm.py` | Anthropic / OpenAI caller with caching |
| `cli.py` | `pack`, `prompt`, `run`, `key` |

## Running it

```bash
pip install openai
export OPENROUTER_API_KEY=sk-or-...

python -m static_analysis.cli extract django__django-14434
python -m static_analysis.cli diff    django__django-14434

python -m intent.cli pack   django__django-14434
python -m intent.cli intent-prompt django__django-14434 A | pbcopy
python -m intent.cli extract django__django-14434 \
  --provider openrouter --model anthropic/claude-sonnet-4.5 --reasoning high
python -m intent.cli prompt django__django-14434 | pbcopy   # paste into a chat
python -m intent.cli run    django__django-14434
python -m intent.cli run    django__django-14434 --model openai/gpt-5.6-terra --reasoning high
python -m intent.cli table  django__django-14434            # tab-separated summary
python -m intent.cli key    django__django-14434            # AFTER a verdict
```

With an OpenRouter key, the five-instance independent extraction is:

```bash
export OPENROUTER_API_KEY=sk-or-...

python -m intent.cli pack \
  django__django-14434 django__django-12663 django__django-13406 \
  pydata__xarray-6461 sphinx-doc__sphinx-8035

python -m intent.cli extract \
  django__django-14434 django__django-12663 django__django-13406 \
  pydata__xarray-6461 sphinx-doc__sphinx-8035 \
  --provider openrouter --model anthropic/claude-sonnet-4.5 --reasoning high
```

Each A/B extraction is a separate API request with no shared conversation.
It writes `intent_a_<model>.json` and `intent_b_<model>.json`, each containing
one detailed `intent` string plus provenance. `comparison_context.json` keeps
the base-code cross-arm relationships for a later comparison request; it is
not shown to either independent extractor.

`intent-prompt` prints one complete independent prompt for manual inspection or
pasting. `prompt` and `run` retain the older joint-comparison workflow.

## Joint-comparison output

`run` writes `result_<model>[_<effort>][_runN].json`:

```json
{
  "instance_id": "...", "model": "...", "reasoning_effort": "high",
  "prompt_version": "intent-compare-v2", "run": 1,
  "verdict": { "arms": {...}, "same_rule": false, "divergent_paths": [...],
               "contradictions": [...], "verdict": "related_but_different" }
}
```

`--mode json` (the default) asks for structured output only. `--mode prose`
gives the readable version; `--mode both` gives prose with a JSON block
appended, and stores the prose alongside the verdict.

A response with no parseable JSON is written to `unparsed_*.txt` rather than
discarded, so a formatting failure is diagnosable.

`table` prints one row per result across instances and models:

```
instance  model  effort  verdict  same_rule  paths  grounded  contradictions  beyond
```

`grounded` counts divergent paths the model marked as resting on pack content
rather than on knowledge of the library. That column is the difference between
reading and recall, and it is the one to watch when comparing models.

## Reasoning effort

Several models default to no reasoning. On django-14434 the finding that
matters -- that a callee-side fix is bypassed by a subclass override while a
caller-side fix is not -- needs actual reasoning, not a fast-path summary.
Sonnet produced it; gpt-5.6-terra at default effort did not.

`--reasoning high` is passed through on OpenRouter. It is part of the cache
key, so the same instance at two effort levels gives two results rather than
one overwriting the other.

## Providers

OpenRouter is used when `OPENROUTER_API_KEY` is set; otherwise the provider is
inferred from the model id, or forced with `--provider`. One key reaches every
model, which is what you want when the point is to compare models.

OpenRouter ids are vendor-namespaced:

```
anthropic/claude-sonnet-4.5
openai/gpt-5.1
google/gemini-2.5-pro
deepseek/deepseek-chat
```

A bare id sent to OpenRouter is rejected up front with a suggested fix, rather
than failing inside an HTTP error.

Model ids appear in output filenames with `/` replaced by `_`, so responses
from different vendors do not collide.

`delta.json` comes from `diff`, not `extract`. Both are needed.

## What a pack contains

Every pack contains the complete base and post-patch definitions of each
changed leaf symbol, a unified source diff, the full merged LibCST+CodeQL fact
delta, base CodeQL facts touching those symbols, comments written by the patch,
added/removed file content, and explicit coverage/gaps. The delta earns its
place by selecting those symbols out of a repository the model never sees -- 1
symbol from 858 files on django-14434.

Facts alone were not enough. Two runs against xarray-6461 established why:
structural facts describe SHAPE, and behaviour lives in the OPERANDS.
`getattr(x, "attrs", {})` and `attrs[1]` differ entirely in their arguments,
and no fact kind carries those without becoming the code.

## What stays out

| Excluded | Why |
|---|---|
| `instance_id` | Public. The model may have memorised the issue and the gold patch |
| Arm labels | The reader must not tell gold from candidate |
| Issue text | A separate intent source; mixing it in means you cannot tell which source did the work |

Every key is always present, empty when there is nothing. If one arm omitted
`stated_reasoning` and the other included it, the arms would differ in SHAPE
and the comparison would measure presentation instead of semantics.

## Why comparison still needs both intents and cross-arm context

Intent extraction is independent: one request sees A and another sees B. This
prevents one implementation from rewriting the model's description of the
other. Comparison is a later request over both extracted intent strings plus
`comparison_context.json`.

The finding that matters there is:

> A fixes the value BEFORE dynamic dispatch selects an implementation.
> B fixes it AFTER, inside one dispatch target.

That is not a fact about either patch alone. It exists in their relationship,
so `comparison_context.json` preserves the base CodeQL edge connecting the
gold-changed caller to the candidate-changed callee. The later comparator sees
that context; neither independent extractor does.

The packets remain A/B-anonymous. `key.json` records which label is gold and
must stay unopened until the intended blind evaluation is complete.

## Determinism

Temperature 0, cached on prompt bytes + model + prompt version. Changing the
prompt changes the key, so a v1 answer can never be silently compared against
a v2 answer.

Run `--repeat 3` on a few instances early. If the verdict flips between runs,
the questions are underspecified and need tightening before anything is scored.

## Question 4 exists because of one instance

On xarray-6461 a candidate comment claimed "if x is a scalar" while the code
tested `len(attrs) > 1` -- a property of an operand list, not of x. The model
absorbed the claim and reported the two patches as aligned. They are not: the
obligation checker's counterexample shows the candidate returning y's
attributes where `{}` was required.

A comment is an assertion by its author. A plausible one that misdescribes its
own code makes an extractor more confident and less correct. Question 4 forces
the check on every instance.
