# fault_loc_eval: evaluation of the OrcaLoca-style fault localizer (`fault_localization/`)

Set up 2026-12-11. Holds all localizer runs and their evaluation "for now" (owner).

| Folder | Holds |
|---|---|
| `exp_population/batches/` | `batch_00` (dev: 14434, 12663, 6461, 13406; copied from experiment-3) and `batch_01`-`batch_05` (copied from experiment-4b, 23 instances) |
| `runs/<id>/` | `localization.json`, `trajectory.jsonl` (agent), `baseline.json` (no-LLM name lookup) |
| `eval/` | `compare.csv`, `compare_details.json` (gold vs candidate vs agent vs baseline); `eval.csv` from `eval_gold` |

The `fault_localization` commands write here by default (`--out fault_loc_eval/runs`, eval to `fault_loc_eval/eval`).
LLM answers are cached in `cache/fault_localization/llm/`.

## Config changes during dev (2026-12-11)
| Change | Why |
|---|---|
| Client retries with back-off (5-120 s, 7 attempts) on 429/5xx | First parallel dev run: Modal rate limits (429) ended runs |
| Conclusion call made even after a failed step (`stop_reason: step_failed`) | 12663: a failed step skipped the conclusion |
| Searcher `max_tokens` 16000 -> 32000 | 12663: reasoning `high` used all 16k tokens, no answer |
| Runs one at a time (`-P 1`) | Rate limits |

The batch_00 runs of 14434, 6461 and 13406 were made with `max_tokens` 16000 (none of their steps hit
that limit). Changing `max_tokens` changes the cache key, so a rerun calls the API again.

## Commands (SDSL root, venv on, OPENROUTER_API_KEY set)
```bash
# agent runs, one at a time
cat fault_loc_eval/exp_population/batches/batch_0{1..5}.txt \
  | caffeinate -i xargs -n 1 -P 1 -I{} python -m fault_localization.cli run --instance-id {}
# baseline + comparison for everything run so far
IDS=$(cat fault_loc_eval/exp_population/batches/batch_0{0..5}.txt)
python -m fault_localization.baseline --ids $IDS
python -m fault_localization.compare  --ids $IDS
```
