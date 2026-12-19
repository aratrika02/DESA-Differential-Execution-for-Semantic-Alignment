# Grader-noise baseline (Experiment 4c, measure 3)

Question: how much do Experiment 4b's DeepSeek grades change when the grading call is repeated on exactly the same
inputs? This gives the noise band against which spec-writer effects (4c) and spec damage (measure 4) are judged.
Set up 2026-12-10.

## What is rerun
Only step 4 (grading), on Experiment 4b's inputs, unchanged: Opus 5.5 spec, Sol patch behaviors, reproduction rerun,
issue and cleaned patch (all 48 instances). Model and settings as 4b's DeepSeek run: `deepseek/deepseek-v4.1-flash-1017`,
reasoning high, frozen `grade-v3`, max 32,000 tokens, up to 3 attempts.

| Check | How |
|---|---|
| Same prompt as 4b | the rendered prompt's sha256 must equal `prompt_sha256` in 4b's `dev_versions/grades_deepseek.json`, else the instance is skipped. Dry run 2026-12-10: 48/48 identical |
| Same request settings | `sent_params_same_as_4b` recorded per instance (temperature 0, max_completion_tokens, JSON mode, reasoning high) |
| New answer, 4b untouched | `--tag` changes only the local cache key (`variant = <tag>-attempt<n>`), not what is sent; separate cache `cache/experiment-4c/llm/B3_grades_noise`; outputs only under `grader_noise/outputs/<tag>/` |
| Metrics code | `noise_metrics.py` reproduces 4b's numbers for the reference run (AUROC 0.94; 22/3/0/23 at t = 0.5) |

Known: OpenRouter provider is not pinned (as in 4b and 4c), so the noise includes provider differences; the 31
Experiment 4 instances were first graded on 2026-11-12.

## Run (from the SDSL root, venv on, key loaded)
```bash
for t in noise1 noise2; do
  cat experiment-4c/exp_population/batches/batch_{00..10}.txt \
    | caffeinate -i xargs -n 1 -P 8 python experiment-4c/grader_noise/grade_noise.py --tag $t --ids
done
python experiment-4c/grader_noise/noise_metrics.py
```
Cost about $0.30 per run. Outputs: `noise_scores.csv` (main score per instance and run), `noise_metrics.csv`
(per run: AUROC, TP/FP/FN/TN and MCC at t = 0.5 / 0.4 / 0.1; per pair: mean and max score difference,
flag flips at t = 0.5, Spearman).
