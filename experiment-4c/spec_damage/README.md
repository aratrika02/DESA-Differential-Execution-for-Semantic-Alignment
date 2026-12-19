# Spec damage (Experiment 4c, measure 4): remove the items that catch drift

Question: if the spec is the answer key, removing the items that catch a drift case should make the grader miss it,
while removing the same number of other items should not. Set up 2026-12-10. Owner's choices: Opus spec (4b) only;
"violated" = p_violated >= 0.5 in 4b's main DeepSeek run; each damaged spec graded once.

## Conditions (22 drift instances; only POST/INV removed, ids kept)
| Condition | Removed | Regraded instances |
|---|---|---|
| D1 decisive item | the first POST/INV id in 4b's `argmax_items` | 15 (7 had their maximum on an uncovered behaviour only: nothing to remove) |
| D2 all violated items | every POST/INV with p_violated >= 0.5 in 4b | 17 (django-10554: all 5 graded items removed) |
| D3 random control | same number as D2, at random (seed 0) from items with p_violated < 0.5 | 16 (shortfall on 4 instances with too few such items; 10554 removes none) |

Instances where a condition removes nothing keep their 4b grade and are not regraded. Plan per instance: `outputs/plan.csv`.

## What stays the same
Grader `deepseek/deepseek-v4.1-flash-1017`, reasoning high, frozen `grade-v3`; Sol behaviors, reproduction rerun,
issue and cleaned patch from 4b. Before any call, the same code rebuilt with the undamaged spec must reproduce 4b's
recorded prompt sha256 (dry run 2026-12-10: all regraded instances match), so the spec is the only change.
Separate cache `cache/experiment-4c/llm/B3_grades_damage` (variant `<cond>-attempt<n>`).

## Reported (damage_metrics.py)
Per condition: mean main score and recall at t = 0.5 / 0.4 / 0.1 on the 22 drift instances; AUROC on 48 with the 26
clean instances' 4b scores unchanged; how many drift instances are flagged only through the unrequested-change score
(spec-only score < 0.5, main >= 0.5). Per instance (damage_scores.csv): main, spec-only and side-effects scores.
Compare with the grader-noise band (`../grader_noise/`: AUROC 0.94-0.97 on the same Opus spec).

## Known effects
- When items are removed, the behaviors they covered become "uncovered" and get an unrequested-change score, so the
  side-effects term can still flag the instance. Reported separately (spec-only vs main score).
- D1/D2 choose items from the grader's own 4b grades (stated ablation, not a blind test).
- One grading run per condition; single instances can move by grader noise (e.g. 11728 in the noise runs).

## Run (from the SDSL root, venv on, key loaded)
```bash
for c in D1 D2 D3; do
  ls experiment-4c/spec_damage/outputs/$c \
    | caffeinate -i xargs -n 1 -P 8 python experiment-4c/spec_damage/grade_damage.py --cond $c --ids
done
python experiment-4c/spec_damage/damage_metrics.py
```
48 grading calls in all (~$0.25-0.40 incl. calls cut off at the token limit).
