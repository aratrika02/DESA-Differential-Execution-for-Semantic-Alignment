# Intent scoring

Scores each patch's intent against an issue-only checklist, so drift can be ranked
and plotted as ROC / PR curves. Full plan: [docs/intent_scoring_plan.md](../docs/intent_scoring_plan.md).

Built so far: **Step 1** (the checklist, prompt frozen at `intent-spec-v6`) **Steps 3–4** (grading each patch and checking the grade; prompt frozen at `intent-grade-v3`) and **Step 5** (unmasking and drift signals).

| File | Does |
|---|---|
| `prompt.py` | Step 1 prompt (`intent-spec-v6`) and its repair prompt |
| `spec.py` | Checks the checklist (quotes, ids, AMB options, STATE new/existing, option settings one-to-one with items, FIX/RULE present, ≤12 items), one repair round, weights, and `expects` (change / keep / compare) |
| `grade_prompt.py` | Step 3 prompt (`intent-grade-v3`), structural repair prompt, quote repair prompt |
| `grade.py` | Step 3 call per anonymous arm; Step 4 checks (structure, silence rules, quotes, evidence IDs, score/case consistency, AMB choices, low coverage) |
| `score.py` | Step 5: checks the grades match the checklist and the old verdict's intents, unmasks with `key.json`, computes the signals and baselines |
| `pairwise_prompt.py`, `pairwise.py` | Option B (prompt frozen at `intent-pair-v2`): one call grades both arms per checklist item plus NEW behaviors an intent reveals; per-arm Step 4 checks; `compute_pair` unmasks |
| `cli.py` | `prompt-spec`, `spec`, `show-spec`, `prompt-grade`, `grade`, `show-grade`, `score`, `table`, `prompt-pair`, `pair`, `show-pair`, `pair-score`, `pair-table` |

```bash
export OPENROUTER_API_KEY=...
python -m intent_scoring.cli spec pydata__xarray-6461 django__django-14434
python -m intent_scoring.cli show-spec pydata__xarray-6461 django__django-14434
```

Step 1 reads only `problem_statement` from the issue cache (never hints, packs,
intents or `key.json`). Output: `outputs/intent_scoring/<id>/intent_spec.json`, or
`invalid_spec.json` when the checklist still fails after the repair round. A rerun
moves the old file to `superseded/`. `--variant run2` writes `intent_spec_run2.json`
and uses a separate cache entry (for the Step 6 noise test). LLM responses are
cached under `cache/intent_scoring/llm/`.

## Grading (Steps 3–4)

```bash
python -m intent_scoring.cli grade <ids>                 # both arms, one call each
python -m intent_scoring.cli show-grade <ids>            # still blind: arms A/B only
# held-out instances keep their intents in the archive:
python -m intent_scoring.cli grade <ids> --packs archive/old_outputs/packs
```

Each call sees the problem statement, the checklist (id, type, change/keep,
statement, numbered AMB options; no weights) and ONE arm's intent
(`intent_{a,b}_z-ai_glm-5.3_high.json`, the files the existing verdicts used).
Nothing in Steps 3–4 reads `key.json`. Output: `grade_A.json`, `grade_B.json`
(or `invalid_grade_<arm>.json`), recording the issue, intent and checklist hashes.

## Scoring (Step 5)

```bash
python -m intent_scoring.cli score $(grep -v '^#' seeds/intent_scoring_eval.txt)
python -m intent_scoring.cli table $(grep -v '^#' seeds/intent_scoring_eval.txt)
```

`score` is the first step that reads `key.json`. It refuses grades made from a
different checklist, prompt or run, or from intents other than the ones the old
verdict compared. Output: `intent_scores.json` per instance and
`outputs/intent_scoring/intent_scores.csv` (with the hand labels joined in).
