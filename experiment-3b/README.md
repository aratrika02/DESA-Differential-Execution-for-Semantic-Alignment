# Experiment 3b

Experiment 3 (`experiment-3/`) on more instances, with a lower λ and the cf-v6 hypothesis prompt from Experiment 5.
Started 2026-11-16.

## Why

In Experiment 3, the drift score R(P) was 0 or 1 on 23 of 31 instances, so the priors and the evidence update rarely mattered:

| Cause | Instances (of 31) |
|---|---|
| Only one hypothesis (K = 1; the v4 prompt says "do not invent ambiguity") | 13 |
| K ≥ 2, but all hypotheses get the same verdict (they share the main fix and differ only in details) | 10 |
| Mixed verdicts, but the evidence update pushed the top hypothesis to ≥ 0.97 | 3 of the 8 mixed |

The judge's verdicts are SATISFIED / VIOLATED only, which adds to this.

## Planned changes (owner, 2026-11-16)

| Item | Experiment 3 | Experiment 3b |
|---|---|---|
| Instances | 31 | 22 (below) |
| λ (evidence update) | 0.25 | lower; value not decided |
| Hypothesis prompt | `hypotheses-v4` | `hypotheses-cf-v6` (Experiment 5; mean K 3.8 on the Experiment 5 pilot) |

**Goal:** find instances with no drift, and see whether R spreads out between 0 and 1 rather than sitting at the ends.

Everything else follows Experiment 3 until decided otherwise.

## Population selection

### Sources

| File | What |
|---|---|
| `cache/dataset/verified_difficulty.csv` | `instance_id`, `repo`, `difficulty` for all 500 Verified instances (downloaded from Hugging Face 2026-11-16, `princeton-nlp/SWE-bench_Verified`; no other fields kept) |
| `cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/results.json` | Which OpenHands patches pass the SWE-bench tests (`resolved`: 265 of 500). Identical to PatchDiff's copy. For the 276 instances with local logs, every per-instance `report.json` agrees with it |
| `patchdiff_extracted/PatchDiff/results/RQ1_OpenHands_runall.json` | PatchDiff: OpenHands patches that pass SWE-bench but fail developer tests that gold passes (23 instances: 19 functionality, 4 coding conventions) |
| `exp_population/swebench_verified_easy_resolved_openhands_codeact21_claude35sonnet.csv` | Owner's list: 141 instances that are `<15 min fix` **and** resolved by OpenHands (same as the two files above combined) |

### Steps

| Step | Rule | Count |
|---|---|---|
| 1 | SWE-bench Verified | 500 |
| 2 | Difficulty `<15 min fix` | 194 |
| 3 | Resolved by OpenHands CodeAct 2.1 (Claude 3.5 Sonnet) | 141 |
| 4 | Repos django, xarray, sphinx | 83 (django 64, xarray 5, sphinx 14) |
| 5 | Clean set: drop developer-test failures (django-12209, django-13933, xarray-4629, sphinx-9230) | 79 |
| 6 | Clean set: drop instances used in earlier studies (Experiment 3 batches, Experiment 5 `initial_testing` batches, `seeds/`, `docs/results.md`): django-13023, django-13406, django-14580, xarray-6461 | 75 (django 59, xarray 3, sphinx 13) |
| 7 | Random pick, seed 0, from each repo's pool sorted by issue number: 12 django, 3 xarray, 5 sphinx | 20 |
| 8 | Add 2 likely positives (fail developer tests): xarray-4629, django-15268 | 22 |

### Decisions

| Decision | Choice | Reason |
|---|---|---|
| Difficulty | `<15 min fix` only | Owner's choice. Easy issues; goal is instances with no drift |
| Candidate patches | OpenHands CodeAct 2.1 (Claude 3.5 Sonnet), resolved only | Same agent as Experiment 3; passing the tests makes no drift more likely |
| Repos | django, xarray, sphinx | Owner's choice; the repos used in Experiment 3 |
| Developer-test failures | Excluded from the clean set | A patch that fails developer tests that gold passes probably changes behavior gold keeps (likely drift) |
| Earlier studies | Excluded | Keeps 3b to new instances. Excludes django-13406 and xarray-6461, whose gold patches were inspected during Experiment 5 prompt development |
| Split | 12 django / 3 xarray / 5 sphinx | Owner asked for 12/4/4. Only 3 xarray instances were eligible (4075, 4094, 4356), so sphinx got the extra one (owner, 2026-11-16) |
| Likely positives | 2: xarray-4629, django-15268 | To check the drift annotator's work (owner). Both fail developer tests and are hand-labelled drift = yes in `docs/results.md`, so they overlap earlier studies (accepted for the positives) |
| Replacement of sphinx-9230 (2026-11-16) | django-15268 | sphinx-9230 was the owner's first pick, but its OpenHands patch is 5.7 MB: ~1,000 files, 992 of them generated `_build/` output, one binary with a quoted file name that Experiment 2's diff parser cannot read. Owner asked for a different one. No instance meets every rule (easy, django/xarray/sphinx, fails developer tests, not used before): the easy ones are 12209 (Experiment 3), 13933 (label conflict: hand label drift = yes, Astra y = 0; maintainers did less than the issue asked) and 4629 (already chosen). Of the rest, django-15022 is new but its developer-test failure comes from a scratch `tests/__init__.py` the patch adds, not from library code. django-15268 was chosen: library-only patch, drift detectable from the issue (complements 4629, whose drift is outside the issue's scope). Cost: it is "1-4 hours", not "<15 min fix". Not chosen: django-7530 (15 min - 1 hour, drift outside the issue's scope like 4629) and the 4 easy sympy failures (other repo, no hand label) |

### Selected instances

`exp_population/clean_20.txt`, `exp_population/likely_positives_2.txt`, `exp_population/selection.json`; made by `exp_population/select_instances.py` (re-running it gives the same list).

| Group | Repo | Instances |
|---|---|---|
| Clean (20) | django (12) | 10914, 12419, 13109, 13417, 13821, 14089, 14373, 14752, 14765, 14787, 16139, 16595 |
| | xarray (3) | 4075, 4094, 4356 |
| | sphinx (5) | 7910, 8269, 8475, 9367, 10449 |
| Likely positives (2) | xarray | 4629 |
| | django | 15268 |

### Notes

- **Resolved and passing developer tests does not mean no drift.** django-13023 passes both and is hand-labelled drift = yes (`docs/results.md`). The 20 clean instances still need drift labels (y); some may turn out to be y = 1.
- **"Passes developer tests" means "not in PatchDiff's failure list".** PatchDiff states it ran developer tests on every resolved patch; harness errors on individual instances were not checked here.
- **xarray-4629's drift is outside the issue's scope** (deep-copying attrs also changes `Dataset.update`). Issue-only hypotheses cannot cover it, so it checks the annotator more than the detector.
- **Candidate patches** for all 22 are in PatchDiff's copy of the run: `patchdiff_extracted/PatchDiff/data/tool_results/20241029_OpenHands-CodeAct-2.1-sonnet-20241022_verified/all_preds.jsonl` (499 instances). The local OpenHands `logs/` folder has only 276. Experiment 3's Stage B reads `logs/<id>/patch.diff`, so it will need to read from `all_preds.jsonl` instead.
- **Metric:** with nearly all instances expected to be y = 0, AUROC on 3b is of little use. More useful: how R is spread on the clean instances and the false-alarm rate, with the 2 positives as a check.
- **One agent, one model:** all candidate patches come from OpenHands with Claude 3.5 Sonnet.
- **Easy issues may give narrower hypotheses** (smaller K, more alike), which could push R back to 0 or 1. Check K and the spread of R.

## Labels (drift annotator)

Script: `ground_truth_labelling/annotate_batch.py` (prepare / submit / status / collect / recheck). Same annotator as Experiment 2: `openai/gpt-6-astra`, reasoning high, prompt `gt-annotate-v1`, Experiment 2's `definitions.md` (sha256 `a9ac913408ed7007…`) and 4 reference examples, same input bundles, answer checks and one-repair rule (Experiment 2's modules imported unchanged). Differences: candidate patches come from `all_preds.jsonl` (written to `ground_truth_labelling/candidate_patches/`), and requests go through OpenRouter's Batch API. Parameters sent follow Experiment 3's rule (only what the model supports): no temperature (Astra does not support it; Experiment 2 sent 0 and OpenRouter dropped it).

Settings (owner, 2026-11-16): **1 run per instance** (Experiment 2 used 2 runs to catch run-to-run disagreement; Astra has no temperature or seed), `max_tokens` 16,000 (Experiment 2: 32,000; past Astra answers used ≤ ~830 visible tokens). Reason: the 2-run batch's estimate ($20.12) exceeded the available balance ($18.44). With 1 run, `decision` in `llm_labels.csv` reads "unanimous" by construction; run-to-run stability is not checked.

Results are kept per annotator model: `llm_runs/<tag>/`, `llm_labels_<tag>.csv` (`--model-tag astra|opus`).

| Run | Job | Cost | Result |
|---|---|---|---|
| Astra, 1 run (2026-11-16) | `astra_20261116-165225` | $1.39 (batch, ~6 min) | 22 valid, all high confidence. Clean 20: 17 × 0, 3 × 1 (xarray-4094, xarray-4356, sphinx-8269; the code facts cited were checked against the diffs and are real; whether they are drift is not yet hand-checked). Likely positives: both 0 (xarray-4629: its drift is outside the edited function the annotator sees; django-15268: annotator saw no base context) |
| Opus 5.5, 1 run (owner, 2026-11-16) | `opus_20261116-170139` | $0.93 (batch, ~10 min) | 22 valid. Agrees with Astra on 19/22. Differs: xarray-4094 and xarray-4356 (Opus 0, medium; Astra 1), django-15268 (Opus 1, medium; Astra 0). Opus's 15268 reason (the overrides skip the 'option operation + DeleteModel → DeleteModel' reduction) matches the 2 developer tests the patch fails (`test_create_alter_index_delete_model`, `test_create_alter_unique_delete_model`). sphinx-8269: both 1. xarray-4629: both 0 |

### Dropped after labelling (owner, 2026-11-16)

| Instance | Reason |
|---|---|
| xarray-4094 | Astra 1, Opus 0, and they disagree on a fact (whether `drop_vars(dim)` removes a meaningful index); dropped rather than settled |
| xarray-4356 | Astra 1, Opus 0 on whether removing the datetime/timedelta guard is drift (judgement call) |
| xarray-4629 | Likely positive whose hand-labelled drift (`Dataset.update`) is outside the edited function the annotator sees: a known blind spot, not a check on the annotator |

Labels of the two likely positives (recorded 2026-11-16):

| Instance | Astra | Opus 5.5 | Hand label (`docs/results.md`) | Status |
|---|---|---|---|---|
| django-15268 | 0 | 1 | drift = yes | dropped (below) |
| xarray-4629 | 0 | 0 | drift = yes | dropped (above: blind spot) |

Also dropped (owner, 2026-11-16; 3b keeps only instances with no drift):

| Instance | Reason |
|---|---|
| django-15268 | Likely positive: Astra 0, Opus 1 (Opus's reason matches the 2 failing developer tests), hand label drift = yes |
| sphinx-8269 | From the clean set, but both annotators 1: non-HTML responses are reported 'working' without the anchor check or redirect reporting |

**Final population: 17** (`exp_population/final_17.txt`; all 5 drops and reasons in `exp_population/dropped_after_labelling.txt`): django 12, xarray 1 (4075), sphinx 4 (7910, 8475, 9367, 10449). Both annotators label all 17 as aligned (y = 0), high confidence.

With no y = 1 left, 3b cannot measure detection (AUROC, recall); it measures how R(P) behaves on patches judged drift-free (spread of R, false alarms). The xarray share is 1 of 17.

## Combined population (owner, 2026-11-16)

Experiment 3's batches (`experiment-3/exp_population/batches/batch_00` – `batch_06`, copied unchanged) plus the 17 above as `batch_07` – `batch_10` (5, 5, 5, 2; order of `final_17.txt`). Files: `exp_population/batches/`; one label per instance in `exp_population/labels.csv`. Experiment 3's y are taken exactly as `experiment-3/analysis/plot_results.py` takes them (Astra labels from experiment-1/-2 `llm_labels.csv`; 12663, 13406, 14349 from the Experiment 3 README). (An earlier copy of Experiment 1's batches was a mistake; moved to `_to_delete/batches_from_experiment-1/`.)

| Part | Batches | Instances | y = 1 (drift) | y = 0 (aligned) | Label source |
|---|---|---|---|---|---|
| Experiment 3 | 00 – 06 | 31 | 22 | 9 | Astra (11 also hand-labelled, all agree) |
| Experiment 3b | 07 – 10 | 17 | 0 | 17 | Astra + Opus 5.5, 1 run each, both 0 |
| **Total** | | **48** | **22** | **26** | |

Watch:
- **Test outcome partly lines up with the label.** Of the 22 drifted, 16 fail the SWE-bench tests and 6 pass; of the 26 aligned, 22 pass and 4 fail (all 17 new ones pass).
- **Difficulty:** the 17 new ones are all `<15 min fix`; 22 of Experiment 3's 31 are harder.
- **Labels from different sources** (Astra 2 runs / hand labels for Experiment 3; Astra + Opus agreement, 1 run each, for the new 17).
- Experiment 3's batch_00 holds the annotator's few-shot examples, and its batches 00 + 01 include the 9 instances inspected during Experiment 5 prompt development.

## Stage A evidence (reproduction + retrieval)

Only the 17 new instances (batches 07–10) are run; batches 00–06 reuse Experiment 3's `reproduction.json` and `retrieved_evidence.json` (neither step sees hypotheses). `stage_a/run_exp3_step.py` runs Experiment 3's `prepare_instance.py`, `reproduce_issue.py` and `retrieve_context.py` unchanged (same prompts, GLM 5.3, `experiment-3/config/stage_a.yaml`, Modal sandbox and git-history checks), with outputs in `experiment-3b/outputs/stage_a/<id>/`; it refuses batches 00–06. `instance.json` written for the 17 on 2026-11-16 (no LLM call).

For the scoring step, Experiment 3's `instance.json`, `reproduction.json` and `retrieved_evidence.json` for the 31 were copied unchanged into `outputs/stage_a/<id>/` (2026-11-16; byte-identical, noted in `COPIED_FROM_EXPERIMENT_3.txt` in each folder). Scoring (owner, 2026-11-16: Opus 5.5, batched): `stage_a/score_evidence_batch.py` (submit / status / collect / recheck) imports Experiment 3's scorer unchanged (Opus 5.5 from `experiment-3/config/stage_a.yaml`, frozen `evidence-v1`, same prompt building, splitting and checks) and sends all 48 as one OpenRouter batch; max_tokens 16,000 (Experiment 3: 32,000; its largest scoring answer was ~2,600 tokens). Writes `evidence_scores.json` in Experiment 3's format. 48 prompts, ~127k input tokens, 1,491 hypothesis × evidence pairs. (`run_exp3_step.py score_evidence` would run the same scorer one call at a time.)

## Stage A hypotheses (cf-v6, all 48)

`stage_a/generate_hypotheses_batch.py` (submit / status / collect / recheck): same generator as the Experiment 5 pilot (prompt `hypotheses-cf-v6`, sha256 checked; Opus 5.5, reasoning high; max_tokens 16,000; same checks and JSON comma repair; Experiment 5's code and `experiment-5/dataset/config/hypotheses.yaml` used unchanged, max 10 hypotheses). Issue text from `instance.json` only. Writes `outputs/stage_a/<id>/hypotheses_initial.json`; each hypothesis also gets `preserved_behavior` = `behavior.keeps`, because Experiment 3's evidence scorer and judge read that field. Job records in `outputs/batch_jobs/`. Tested offline on one saved Experiment 5 answer (2026-11-16).

## Stage A update: p_i(1)

**λ = 0.15** (owner, 2026-11-16), chosen from Stage A numbers only (no R(P), no labels): the largest value at which no instance's top posterior reaches 0.95 (0.25 → 6, 0.20 → 3, 0.15 → 0, 0.10 → 0; leader changes 1 at every value). `stage_a/update_probabilities_3b.py` runs Experiment 3's `update_probabilities.run_one()` unchanged twice: λ = 0.25 (for comparison with Experiment 3) → `*_lambda0.25.json`; λ = 0.15 → `hypotheses_updated.json`, `stage_a_output.json` (used by Stage B).

Evidence scores (`evid_opus_20261116-205148`, $1.52): 48/48 ok; 272 of 1,491 pairs nonzero; evidence favours the top-prior hypothesis in 32, ties it in 7, favours another in 8, all zero in 1. Leader changes in 1 instance (xarray-6461: H1 length guard → H2 always x's attrs; the docstring and code comments say "keep the attrs of x").

| Same 31 instances | K = 1 | Median top prior | Median top p_i(1) | Top p_i(1) ≥ 0.95 | ≥ 0.99 | Leader changed | Unmoved |
|---|---|---|---|---|---|---|---|
| Experiment 3 (v4, λ = 0.25) | 13 | 0.85 | 0.98 | 19 | 13 | 0 | 18 |
| Experiment 3b (cf-v6, λ = 0.25) | 0 | 0.65 | 0.77 | 4 | 0 | 1 | 1 |
| Experiment 3b (cf-v6, λ = 0.15) | 0 | 0.65 | 0.71 | 0 | 0 | 1 | 1 |

17 new instances (λ = 0.15): median top prior 0.78 → p_i(1) 0.84; none ≥ 0.95.

## Stage B

| Step | Instances | Script | Notes |
|---|---|---|---|
| B0 prepare patch | 17 new (31 reuse Experiment 3's, copied) | `stage_b_steps.py prepare` / `copy-exp3` | Experiment 3's `prepare_patch.py` unchanged; patches from `ground_truth_labelling/candidate_patches/` (PatchDiff's copy of the run). 2026-11-16: all 17 applied (sphinx-10449 with `git apply --recount`) |
| B1 patch behaviors | 17 new | `stage_b_steps.py behaviors` | Experiment 3's `infer_patch_behaviors.py` unchanged (DeepSeek V4.1 Flash, `behaviors-v1`), one call each |
| B2 judge | all 48, every hypothesis | `judge_batch.py` (submit / status / collect / recheck) | Experiment 3's judge code and frozen prompt `judge-direct-v1` unchanged, but **model `openai/gpt-6.1-sol`** instead of Experiment 3's `openai/gpt-5.6-sol` (see below); via OpenRouter's Batch API; max_tokens 8,000 (Experiment 3: 32,000; largest Experiment 3 answer ~4,100) |
| Risk | all 48 | `calculate_risk_3b.py` | Experiment 3's `calculate_risk` unchanged; R at λ = 0.15 and λ = 0.25; `outputs/risk_summary.csv` |

**Judge model changed (owner, 2026-11-16):** B2 uses `openai/gpt-6.1-sol` (half the price of `openai/gpt-5.6-sol`: $2 / $10 per M tokens vs $4 / $20). Experiment 3 chose 5.6 Sol on its dev set; 6.1 Sol was not checked there. B2 sets q_i, so any difference in R between Experiment 3 and 3b (including the λ = 0.25 comparison on the shared 31) mixes three changes: hypotheses (v4 → cf-v6), λ (0.25 → 0.15) and judge (5.6 Sol → 6.1 Sol). The comparison with Experiment 3 is therefore less clean.

## Results (2026-11-16)

Judge batch `judge_sol61_20261116-212500`: 165/165 judgments valid, $1.03. Risk: `calculate_risk_3b.py` → `outputs/risk_summary.csv`. Figures: `analysis/plot_results_3b.py` → `analysis/figures/fig_r1` … `fig_r6c`; Stage A figures: `analysis/plot_hypotheses.py` → `fig_h1` … `fig_h3`.

| | AUROC | Average precision |
|---|---|---|
| Exp 3, 31 (v4, λ 0.25, GPT-5.6 Sol) | 0.76 | 0.86 |
| 3b, same 31 (cf-v6, λ 0.15, GPT-6.1 Sol) | 0.95 | 0.98 |
| 3b, all 48 | 0.90 | 0.83 |
| Exp 4, same 31 (spec, Opus grader / DeepSeek grader) | 0.87 / 0.91 | 0.90 / 0.93 |

R is rounded to 6 decimals before AUROC / AP, as in Experiment 3's own analysis: an all-fail instance has R = 1 up to floating noise, and without rounding the noise breaks ties (Exp 3 would read 0.74 instead of 0.76). Threshold metrics are unaffected (no R near 0.4 or 0.5).

### Threshold (owner, 2026-11-16)

**t = 0.4, chosen after seeing 3b's results** (from the precision / recall / F1 vs threshold curve). Reported next to **t = 0.5**, which Experiment 3 set before any 3b data. The only instance between the two is django-13406 (R = 0.44, y = 1): caught at 0.4, missed at 0.5; nothing else changes. Metrics are flat for any t between about 0.3 and 0.75, and identical for λ = 0.15 and 0.25 at both 0.4 and 0.5. **t = 0.4 is to be fixed in advance for the next evaluation** (e.g. the full Verified run), so that its results there are not tuned on the data.

| 3b, all 48 (22 drift, 26 clean) | TP | FP | FN | TN | Precision | Recall | F1 | Specificity | Accuracy | Balanced acc. | MCC |
|---|---|---|---|---|---|---|---|---|---|---|---|
| t = 0.5 | 21 | 7 | 1 | 19 | 0.75 | 0.95 | 0.84 | 0.73 | 0.83 | 0.84 | 0.69 |
| t = 0.4 (post hoc) | 22 | 7 | 0 | 19 | 0.76 | 1.00 | 0.86 | 0.73 | 0.85 | 0.87 | 0.74 |

| Same 31 (22 drift, 9 clean) | TP | FP | FN | TN | Precision | Recall | F1 | Specificity | Accuracy | Balanced acc. | MCC |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Exp 3, t = 0.5 | 17 | 2 | 5 | 7 | 0.89 | 0.77 | 0.83 | 0.78 | 0.77 | 0.78 | 0.51 |
| Exp 3, t = 0.4 | 17 | 3 | 5 | 6 | 0.85 | 0.77 | 0.81 | 0.67 | 0.74 | 0.72 | 0.42 |
| 3b, t = 0.5 | 21 | 3 | 1 | 6 | 0.88 | 0.95 | 0.91 | 0.67 | 0.87 | 0.81 | 0.67 |
| 3b, t = 0.4 (post hoc) | 22 | 3 | 0 | 6 | 0.88 | 1.00 | 0.94 | 0.67 | 0.90 | 0.83 | 0.77 |

False alarms at t = 0.5 (and 0.4), clean instances: xarray-4075, sphinx-7910, django-13821, django-14089 (new 17); django-14559, django-11477, xarray-6938 (Experiment 3's 31). Mostly over-specific leading hypotheses (a detail the issue did not ask for, an edge input, the fix in another place); see `fig_r5_false_alarms.png`.

Caveats: three changes at once (hypotheses, λ, judge model), so the gain cannot be credited to one; small samples (9 clean instances in the 31); y from LLM annotators (Astra for the 31, Astra + Opus agreement for the 17), not hand-checked.

Caveat: Opus 5.5 also writes the hypotheses (cf-v6) in Experiment 3b, so its labels and the hypotheses would come from the same model.

Notes from `prepare` (2026-11-16): prompts ~10–12k tokens each. django-14089 and django-15268 get no base-context block (their edits add methods at class level, which Experiment 2's context rule does not cover; rule unchanged).

## Open decisions

- λ value

- Models per step (Experiment 3's choices by default)
- How Stage B reads candidate patches (`all_preds.jsonl`)
