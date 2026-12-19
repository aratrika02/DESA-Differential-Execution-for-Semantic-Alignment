# fault_localization: OrcaLoca-style fault localization over OpenRouter

Stage 1 of the two-stage plan (localization agent -> suggested locations -> code analysis agent).
Given an issue and a base-commit checkout, it returns the files, classes and methods likely to need
changes. It is our own implementation of OrcaLoca's search agent (ICML 2025; repo commit `cbaf265`),
with no LlamaIndex, Docker, Torch or reproduction stage. All LLM calls go through OpenRouter.
Adapted code is MIT-licensed; see `THIRD_PARTY_NOTICE.md`.

Status (2026-12-11): built and tested offline (13 tests, scripted LLM). Graph build checked on Django
at the 14434 base commit (3.3 s). **No run with a real model yet.** Model (2026-12-11): `qwen/qwen4-35b-a3b` for searcher (reasoning high) and scorer (reasoning explicitly off, `effort: none`), both pinned to the Modal provider on OpenRouter with fallbacks off; the provider that served each call is recorded. Prompts not locked.

## The four OrcaLoca mechanisms

| Mechanism | Where | What it does |
|---|---|---|
| Repository CodeGraph | `codegraph.py` | AST graph: directory / file / class / function / method / global nodes; `contains` edges (parent -> child) and `references` edges (caller -> callee, plain-name calls); UIDs `file::Class::method`; inverted index of names defined more than once |
| Priority-based action scheduling | `scheduler.py`, `agent.py` | Heap queue. Priority: LLM action 1, decomposed action 2, related file 2. A repeated LLM proposal raises the action's count, and the count replaces its priority on re-sort. Redundant actions skipped (seen before; `search_class` = `search_callable` on the same name; result already retrieved) |
| Action decomposition with relevance scoring | `agent.py` `_decompose`, `scorer.py` | Class result -> every method scored 0-100 by the scorer sub-agent, top 3 above 75 queued. File result -> functions and classes of at most 100 lines scored, top 2 queued. Disambiguation -> candidate locations queued (methods scored first). Plus the file holding each result |
| Distance-aware context pruning | `agent.py` `_prune` | Each kept result gets the mean CodeGraph distance (shorter of the two directed paths) to the current potential bug locations; the 12 closest form the context the LLM sees. Disambiguation, skeleton and file results are not kept |

Per step: one searcher call (observation, potential bug locations, new actions), one action executed,
scorer calls for any decomposition. It ends when the queue is empty or after `max_steps`, then a
conclusion call names the bug locations.

## Run (from the SDSL root, venv on, `OPENROUTER_API_KEY` set)

```bash
python -m fault_localization.cli graph  --instance-id django__django-14434          # graph only, no LLM
python -m fault_localization.cli prompt --instance-id django__django-14434          # first prompt, no LLM
python -m fault_localization.cli run    --instance-id django__django-14434 \
       --searcher-model <openrouter id> [--scorer-model <id>] [--hints hints.json]
python -m pytest -q fault_localization/tests
```

- `--instance-id`: the issue comes from `cache/dataset/swe_bench_verified.jsonl` and the repo from
  `work/<id>/base`, unless `--repo` / `--issue-file` is given. The scorer uses the searcher's model
  unless set.
- `--hints`: JSON list of `{"keyword", "file_path", "class_name"}`, for example functions the tracer
  saw. They are queued first and named in the first prompt (OrcaLoca's tracer input).
- Output: `outputs/fault_localization/<id>/localization.json` and `trajectory.jsonl` (every step: raw
  answer, parsed observation, proposals, executed action, scores, what was queued, context with
  distances, queue). LLM answers are cached in `cache/fault_localization/llm/`.

`localization.json` holds `bug_locations` (the LLM's conclusion), `top_k_from_context` (the 3 closest
context entries: OrcaLoca's top-k retrieval mode), `stop_reason`, `explore_steps`, token and cost
totals by role, graph stats and prompt sha256s.

## Baseline and comparison (evaluation only)
- `python -m fault_localization.baseline --ids <ids>`: no-LLM baseline. Code-like names and traceback
  frames from the issue, looked up in the same CodeGraph, ranked by a fixed rule (traceback frames
  closest to the error first, then `Class.method` matches, then rare names). Writes
  `outputs/fault_localization/<id>/baseline.json` with the top 5 (`bug_locations`) and every match (`all_matches`).
- `python -m fault_localization.compare --ids <ids>`: functions edited by the gold patch vs the candidate
  patch (OpenHands; root-level scratch files dropped) vs the agent (conclusion, conclusion + top-3 context)
  vs the baseline (top 5, all matches). Scores each against gold and against the candidate's edited
  functions. Writes `outputs/fault_localization/eval/compare.csv` and `compare_details.json`.

## Differences from OrcaLoca

| Item | OrcaLoca | Here | Why |
|---|---|---|---|
| LLM access | LlamaIndex: Anthropic / OpenAI / Vertex | OpenRouter, any model id; SDSL call rules (temperature 0 / seed / token field / JSON mode only where supported); disk cache; settings and cost recorded | Your protocol, cheaper models |
| Stopping | Queue empty, or BERT early stop (15 near-identical observations) | Queue empty, or `max_steps` (40) | No Torch; a fixed cap is easier to report |
| Unreadable JSON | Fails the step | Re-asks up to 2 times (`JSON_REPAIR` prompt), then treats the step as having no new actions | Cheaper models break format more often |
| Scorer answer | `int(text)`, crashes otherwise | First integer 0-100 in the answer; none -> 0, recorded as `unparsed` | Same |
| Action arguments | Passed as given | Unknown tools/args dropped and logged; `None`/empty values removed | Same |
| Async functions | Not in the graph | In the graph | Django has async code |
| Files that fail to parse | Crash | Skipped, listed in graph stats | Robustness |
| Call edges from nested-class methods | Create empty "phantom" nodes | Skipped | Phantom nodes break type lookups |
| Graph lookups | Whole-graph DFS per query | Dictionary lookups | Speed; same results (DFS is only used for unique names) |
| Top-k output decode | `search_callable` results lose the class name | Decoded from the node UID | Correct class names |
| Temperature | 0.1 | 0 where supported (configurable) | SDSL protocol |

Kept on purpose, even where odd: message order (current instruction before the issue), sibling
methods being unreachable in the directed graph (distance 999999), a disambiguation ranking that
keeps only the best candidate when 3 or fewer pass the threshold, and the related-file push after
every result.

## Cost drivers (measure on dev before any batch)
- A class result scores **every** method of the class (Django's `BaseDatabaseSchemaEditor`: 68 scorer calls).
- A file result scores every function and small class in the file, and the file holding each result
  is queued after almost every step, so file scoring happens often.
- The searcher prompt grows with past observations and up to 12 context entries (roughly 2.4k tokens
  of fixed prompt before any code).
- OrcaLoca reports ~$0.87 per instance for search with Claude 3.5 Sonnet; cheaper models should cost
  less, but scorer call counts stay the same.

## Not done
- No live run; behaviour with GLM / Qwen (JSON format, integer scores, how many steps) is unknown.
- Prompt lock is `null` in `config/default.yaml`. Fill in the sha256s when the prompts are frozen.
- Localization accuracy: `python -m fault_localization.eval_gold --ids <ids>` scores each run against
  the functions/methods the gold patch edits (OrcaLoca's file match, function match, function match
  precision, plus hit and recall), for the conclusion, the top-k context and their union. Writes
  `outputs/fault_localization/eval/eval.csv` and `eval_details.json`. The gold patch is read only by
  this script, never by the agent. `--gold-only` prints the gold locations.
