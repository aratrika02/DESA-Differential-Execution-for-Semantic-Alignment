# Experiment 1 — y vs y_hat, first look (17 instances)

Run: 2026-10-20, `python3 experiment-1/y_vs_yhat/compare.py`. Instances: batches 01-04 with both
y (LLM annotator, `openai/gpt-6-astra`, prompt gt-annotate-v1, **not yet adjudicated**) and
y_hat (frozen SDSL intent gap, `pair_disagreement`). Excluded: sphinx-10614 and django-10554
(judge over-reasoning, no y_hat), xarray-7393 (evidence pack exceeds model context).

## Answers

| Question | Answer (n = 17) |
|---|---|
| How many failed patches are intent-misaligned (y=1)? | **13 / 17 = 76%** (Wilson 95% CI about 53–90%) |
| How many of those does SDSL flag (y_hat > 0)? | **12 / 13** (recall 0.92) — but it also flags **3 / 4** aligned patches |
| Does y_hat separate misaligned from aligned? | **No.** AUROC **0.48** (95% bootstrap CI 0.12–0.87), i.e. chance. AP 0.74 vs 0.76 for flagging everything. |
| Optimum threshold for y_hat | None useful. Best F1 (0.87) is at t = 0 = flag every patch; best Youden J is 0.17 (t = 0.10: 12 TP / 3 FP / 1 FN / 1 TN). |

## Exploratory (post hoc, not the frozen y_hat)

`1 − pair_cand_score` (how poorly the candidate's own intent covers the issue checklist; gold not involved):
AUROC **0.88** (CI 0.69–1.00), AP 0.95. At t = 0.20: 9 TP / 0 FP / 4 FN / 4 TN (precision 1.00, recall 0.69).
This signal was chosen after seeing the results on these 17 instances, so it must be tested on new instances before any claim.

## Sensitivity

Dropping the 4 review-flagged y labels (15973, 11728, 13551, 11820): n = 13, AUROC 0.57 (CI 0.17–0.94). Still chance-level.

## Why y_hat fails here (see errors.md)

- **False alarms come from gold, not the candidate.** The two aligned patches with the highest gaps had *low gold* scores
  (10999: gold 0.35 vs candidate 1.00; 11477: gold 0.50 vs 0.90). A gap measures |gold − candidate|, so a weak gold intent
  produces a big gap even when the candidate is fine. 10999 is the module-level-edit instance with thin evidence.
- **Misses are regressions invisible to the intent description.** 13810 (gap 0.00): both intents score 1.00; the candidate's
  defect (adapting the handler after constructing middleware) breaks mixed sync/async chains, which the intent text does not capture.
- **Mismatch of definitions.** y asks "is the candidate misaligned with the problem statement?"; y_hat asks "does the candidate
  differ from gold?". On failed patches these diverge.

## Caveats

- Only 4 aligned instances: one instance moves the FPR by 0.25; every CI is wide.
- y is LLM-annotated and not yet adjudicated; 4 of 13 positives are on the review list.
- Results are for SWE-bench-failing patches only (Level 1).
