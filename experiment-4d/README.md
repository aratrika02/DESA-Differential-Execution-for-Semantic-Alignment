# Experiment 4d: Experiment 4b with a different spec writer (Qwen4-35B-A3B)

Same as Experiment 4c (`experiment-4c/`), with the Part A spec written by **Qwen4-35B-A3B** (`qwen/qwen4-35b-a3b`)
instead of Kimi K2.6. Everything else is Experiment 4b's: same 48 instances and labels, frozen prompts, patch evidence,
reproduction reruns, Sol patch behaviors, grader (DeepSeek V4.1 Flash) and thresholds. Together with 4b (Opus 5.5) and
4c (Kimi K2.6) this gives three spec writers graded the same way. Set up 2026-12-10.

## What is rerun and what is reused
| Step | In 4d |
|---|---|
| 1a reproduction, 1b retrieval | reused (`experiment-3b/outputs/stage_a/`) |
| **1c spec (Part A)** | **rerun with Qwen4-35B-A3B**, frozen `issue-spec-v2` |
| 2a patch-analysis agent, 2b reproduction replay, 3 Sol behaviors | reused: copied unchanged from 4b (`COPIED_FROM_EXPERIMENT_4B.txt`; same files as 4c) |
| **4 grading** | **rerun**, DeepSeek V4.1 Flash, frozen `grade-v3`, against the Qwen spec |
| 5 metrics / plots | `analysis/metrics_4d.py`, `analysis/plot_4d.py` (4d vs 4c vs 4b vs 3b) |

## Settings
| Item | Value |
|---|---|
| Spec writer | `qwen/qwen4-35b-a3b`, reasoning high, max_tokens 32,000, up to 3 attempts. Supports temperature, so 0 is sent (as for Kimi; not for Opus) |
| Price (OpenRouter list fetched 2026-12-10) | $0.024 / $0.144 per million input / output tokens |
| Grader | `deepseek/deepseek-v4.1-flash-1017` (config/part_b.yaml), as 4b and 4c |
| Thresholds | t = 0.5 (main), 0.4, 0.1; fixed before any 4d result |

## Code changes against Experiment 4c
| File | Change |
|---|---|
| `config/part_a.yaml` | spec model `qwen/qwen4-35b-a3b` (4c: `moonshotai/kimi-k2.6`) |
| all scripts | `experiment-4c` -> `experiment-4d` (output folder, LLM caches `cache/experiment-4d/llm/...`) |
| `analysis/metrics_4d.py` | from `metrics_4c.py`; adds exp4d (this run), exp4c read from `experiment-4c/outputs/` |
| `analysis/plot_4d.py` | from `plot_4c.py`; three methods, curves and t = 0.5 figures |

Checks (2026-12-10, no API calls): 17/17 tests pass; batch 00 Part A prompts byte-identical to 4c's (`--dry-run`);
`metrics_4d.py` reproduces 4c (AUROC 0.84) and 4b (0.94). Leftover `analysis/scores_4c.csv` and `metrics_4c.csv` in this
folder come from a setup check before the script was renamed; ignore them.

**Do not run** `part_b/analyze_patch.py`, `rerun_reproduction.py` or `infer_patch_behaviors.py` here (copied only
because `grade_spec.py` imports from them; the first two would overwrite reused files).

## Run (from the SDSL root, venv on, key loaded)
```bash
python experiment-4d/part_a/generate_spec.py --batch 00                       # first look: 4 dev specs
cat experiment-4d/exp_population/batches/batch_{01..10}.txt \
  | caffeinate -i xargs -n 1 -P 8 python experiment-4d/part_a/generate_spec.py --ids
cat experiment-4d/exp_population/batches/batch_{00..10}.txt \
  | caffeinate -i xargs -n 1 -P 8 python experiment-4d/part_b/grade_spec.py --ids
python experiment-4d/analysis/metrics_4d.py && python experiment-4d/analysis/plot_4d.py
```

## Known limitations
| Item | Effect |
|---|---|
| Prompt tuned on Opus | `issue-spec-v2` was developed with Opus; a small model may fail the format checks (verbatim quotes) more often |
| Small model | 35B total, ~3B active parameters per token: a much smaller writer than Opus or Kimi. 4d compares a weaker spec writer, not only a different family |
| Grader noise | measured on the Opus spec only (`experiment-4c/grader_noise/`): AUROC 0.94-0.97, MCC 0.79-0.92 across 3 runs |
| Same as 4b/4c | DeepSeek chosen as grader after Exp 4 results; 17 new instances are easy negatives; LLM labels |
