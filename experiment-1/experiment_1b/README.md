# Experiment 1b: logprob intent-alignment score

Question: given SDSL's evidence about the **candidate patch only**, how likely is it that the patch is
intent-misaligned with the issue, and does that score rank the ground-truth labels y?
This replaces steps 7-9 (pairwise intent gap) of Experiment 1 with a candidate-only logprob score.

## Inputs (`build_inputs.py` -> `inputs/<id>.json`, `inputs/manifest.csv`)
| Part | Source |
|---|---|
| Issue text | `cache/intent_comparison/swe_bench_verified_issues.jsonl` `problem_statement` (no hints) |
| Checklist | step 6 `outputs/intent_scoring/<id>/intent_spec.json` (intent-spec-v6), all items; AMB items keep their options |
| Candidate intent | step 5 `outputs/packs/<id>/intent_<arm>_z-ai_glm-5.3_high.json` (intent-extract-v5), arm = candidate per `key.json` |

Not given to the scorer: gold patch or its intent, raw diff, tests, `key.json`, y.

## Scores (`score.py`, prompts in `prompts.py`, version `exp1b-v1`)
| Score | Question | Value |
|---|---|---|
| **score_a (main)** | "Does this patch do what the issue asks, without changing behaviour that the issue or the existing code requires to stay the same?" (issue + intent + FIX/RULE/STATE/PRES items as requirements + AMB items as "points the issue leaves open", with their options) | P(No)/(P(Yes)+P(No)) at the answer token, mean of K calls |
| score_b (secondary) | "Does this patch satisfy this requirement?" once per FIX/RULE/STATE/PRES item (AMB items not scored) | per item P(No), mean of K calls; instance score = weighted mean with the checklist weights (FIX 2, RULE 2, STATE 1, PRES 1) |

Higher = more likely misaligned. Main score named before any results were seen.

## Frozen settings
| Setting | Value |
|---|---|
| Model | `deepseek/deepseek-v4.1-flash-1017` |
| Provider | OpenRouter, pinned to Morph, no fallbacks, `require_parameters` |
| Reasoning | off (`reasoning.enabled = false`) |
| Sampling | temperature 0, max_tokens 5 |
| Logprobs | `top_logprobs` 10 |
| K | 5 identical calls per question, averaged |
| Retries | up to 3 attempts per call for an unusable answer; transport errors (429, 402 in-flight, 5xx) retried with backoff |

## Sets
| Set | Instances | Use |
|---|---|---|
| dev | batch_00 (14434 y=0, 12663 y=1, 6461 y=1, 13406 y=1) | check that prompts parse and scores spread; prompts may change here only |
| eval | batches 01-04 that have a candidate intent and a checklist (19; xarray-7393 has no intent) | run once with frozen prompts; report both scores |

## Evaluation (`compare.py`)
AUROC with class-stratified bootstrap 95% CI (4000 resamples, seed 0) and AP, for score_a, score_b, the old intent gap
and y1_hat, on each score's own instances and on the instances all four share. The (a) vs (b) comparison is
exploratory (n = 19). Decision on running steps 5-6 for batches 08-10 is taken after the eval results.

## Decisions log
| Decision | Date |
|---|---|
| Logprob scoring with DeepSeek V4.1 Flash 1017, reasoning off: GLM 5.3 cannot disable reasoning and its answer-token probabilities collapse (P(Yes) 0.997 on a borderline probe); DeepSeek reasoning-on also collapsed (P(Yes) 1.000) or returned no logprobs | 2026-11-03 |
| K = 5: identical reasoning-off calls gave P(No) 0.562 and 0.321 on the same probe (host-side non-determinism; logprobs quantised in steps of 0.125) | 2026-11-03 |
| Both scores run; (a) main, (b) secondary | 2026-11-03 |
| AMB items kept in the inputs and shown in (a) as "points the issue leaves open" (with their options); not scored in (b). Matches the SDSL pipeline, where AMB items are compared, not scored | 2026-11-03 |
| Dev check on batch_00 first, then eval on batches 01-04 | 2026-11-03 |
