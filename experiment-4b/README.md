# Experiment 4b: Experiment 4 on Experiment 3b's population

Experiment 4 (`experiment-4/`) run unchanged on the 17 new instances of Experiment 3b, so that Experiment 4's approach
(issue spec + patch behavior grading) and Experiment 3b (cf-v6 hypotheses, R(P)) are compared on the same 48 instances.
Set up 2026-11-17.

## Population
Same 48 instances, batches and labels as Experiment 3b (`exp_population/batches/batch_00..10.txt` and
`exp_population/labels.csv`, copied unchanged from `experiment-3b/exp_population/`).

| Part | Batches | Instances | y = 1 (drift) | y = 0 (aligned) | Results |
|---|---|---|---|---|---|
| Experiment 4 | 00 - 06 | 31 | 22 | 9 | reused: Experiment 4's outputs copied unchanged |
| Experiment 3b's new instances | 07 - 10 | 17 | 0 | 17 | run in 4b |
| Total | | 48 | 22 | 26 | |

The 17 new instances are all labelled aligned (Astra + Opus 5.5, 1 run each, both 0; see the Experiment 3b README), so on
them 4b measures false alarms and the spread of scores, not recall.

## Decisions (owner, 2026-11-17)
| Decision | Choice | Reason |
|---|---|---|
| Models | Experiment 4's, unchanged: Opus 5.5 spec writer, GLM 5.3 patch-analysis agent, GPT-5.6 Sol patch behaviors | Any difference from Experiment 4 then comes only from the new instances (3b changed its judge model, which mixed its comparison with Experiment 3) |
| Prompts | Experiment 4's frozen prompts, unchanged (`issue-spec-v2`, `patch-analysis-v1`, `patch-behaviors-v1`, `grade-v3`); sha256 locks in `config/` | Same as Experiment 4 |
| Grader | **DeepSeek V4.1 Flash only** (`deepseek/deepseek-v4.1-flash-1017`, reasoning high, frozen `grade-v3`), run with `grade_spec.py --model ... --save-as deepseek` -> `dev_versions/grades_deepseek.json`, as in Experiment 4's post hoc grader check. Opus 5.5 and GLM graders not run on the 17. Main 4b score = DeepSeek `scores.main` on all 48 (31 from Experiment 4's DeepSeek run of 2026-11-12, 17 new) | Owner's choice (2026-11-17). Experiment 4 already has DeepSeek grades for the 31, so one grader covers all 48. Opus labelled the 17 new instances, so a non-Opus grader avoids grading with the labeller. Caveat: DeepSeek became a candidate after its Experiment 4 results on the 31 were seen (AUROC 0.91 vs Opus 0.87), so on the 31 its numbers are not a blind test; on the 17 they are. DeepSeek's scores are coarse (Experiment 4: 10 distinct values, mostly 0.0 or 1.0), which gives AUROC many ties |
| Thresholds | Fixed before any 4b result: **t = 0.5 (main)**; also reported t = 0.1 (Experiment 4) and t = 0.4 (Experiment 3b, chosen after its results). A score >= t is a flag | 0.5 was used by both Experiment 4 and 3b |
| How calls are sent | One by one through Experiment 4's own code (max_tokens 32,000, up to 3 attempts), not OpenRouter's Batch API | Only 17 instances; no new calling code |
| Runs per instance | 1 | As in Experiment 4 |

## Reused inputs
| Input | For the 17 new | For the 31 shared |
|---|---|---|
| Issue (`instance.json`), retrieved evidence, reproduction report and transcript | `experiment-3b/outputs/stage_a/<id>/` (made by 3b with Experiment 3's code, GLM 5.3) | not rerun |
| Cleaned candidate patch (`patch_static_context.json`) | `experiment-3b/outputs/stage_b/<id>/` (3b, Experiment 3's `prepare_patch.py`; sphinx-10449 applied with `git apply --recount`) | not rerun |
| Experiment 4 outputs (spec, patch evidence, reproduction rerun, behaviors, grades incl. `dev_versions/grades_deepseek.json`) | made in 4b | `outputs/part_a/<id>/`, `outputs/part_b/<id>/` copied unchanged from `experiment-4/outputs/` (`COPIED_FROM_EXPERIMENT_4.txt` in each folder; checked identical with `diff -r`) |

Check (2026-11-17): for the 31, the inputs Experiment 4 read from `experiment-3/outputs/` (`instance.json`,
`retrieved_evidence.json`, `reproduction.json`, `patch_static_context.json`) are byte-identical to 3b's copies.
3b did not copy `reproduction_transcript.json` for the 31; 4b does not rerun them, so nothing is affected.
All 17 new instances have every input; their reproductions all ended `reproduced`; retrieved evidence M = 4-15.

## Code
Copied from `experiment-4/` (same layout). Changes against Experiment 4 (`diff -r experiment-4/part_a experiment-4b/part_a`,
same for `part_b` and `config`), nothing else:

| File | Change |
|---|---|
| `part_a/generate_spec.py` | inputs from `experiment-3b/outputs/stage_a/`; LLM cache `cache/experiment-4b/llm/A_issue_spec` |
| `part_b/analyze_patch.py` | `instance.json` from `experiment-3b/outputs/stage_a/` |
| `part_b/rerun_reproduction.py` | reproduction transcript from `experiment-3b/outputs/stage_a/` |
| `part_b/infer_patch_behaviors.py` | LLM cache `cache/experiment-4b/llm/B2_behaviors` |
| `part_b/grade_spec.py` | issue from `experiment-3b/outputs/stage_a/`; LLM cache `cache/experiment-4b/llm/B3_grades` |
| `config/part_b.yaml` | `patch_source` from `experiment-3b/outputs/stage_b/` |
| all scripts | usage lines and docstrings name `experiment-4b/` and `experiment-3b/outputs/` |

Code imported from `experiment-3/stage_a/` (OpenRouter wrapper `llm.py`, search tools, sandbox) is used from there, unchanged.
`tests/` copied unchanged. `config/part_a.yaml` unchanged. Prompts copied without `prompts/archive/` (Experiment 4's dev versions).

| File | Does |
|---|---|
| `analysis/metrics_4b.py` | Per-instance scores (`analysis/scores_4b.csv`) and metrics (`analysis/metrics_4b.csv`) for the Opus grader, the DeepSeek grader and Experiment 3b's R(P) (lambda 0.15), on all 48, the 31 shared and the 17 new; AUROC (scores rounded to 6 decimals, as in 3b), TP / FP / FN / TN, precision, recall, specificity, balanced accuracy, MCC at t = 0.5, 0.1, 0.4; median score of the clean instances |

Checks before the run (2026-11-17, no API calls): 17/17 tests pass in `experiment-4b/tests` (same as `experiment-4/tests`);
`--dry-run` builds all 17 prompts for Part A and for the Part B agent; `metrics_4b.py` on the copied files gives Experiment 4's
numbers for the 31 (Opus AUROC 0.87, 19/2/3/7 at t = 0.5; DeepSeek 0.91, 22/2/0/7) and 3b's (0.95 on 31, 0.90 on 48).

## Run (17 new instances, batches 07-10)
From the SDSL root on the Mac (`.venv` active, `OPENROUTER_API_KEY` set, Modal logged in), in this order:

```bash
for b in 07 08 09 10; do python experiment-4b/part_a/generate_spec.py --batch $b; done         # Part A: spec (Opus)
for b in 07 08 09 10; do python experiment-4b/part_b/analyze_patch.py --batch $b; done         # B1: agent on patched repo (GLM, Modal)
for b in 07 08 09 10; do python experiment-4b/part_b/rerun_reproduction.py --batch $b; done    # B1b: replay before/after (Modal, no LLM)
for b in 07 08 09 10; do python experiment-4b/part_b/infer_patch_behaviors.py --batch $b; done # B2: behaviors (Sol)
for b in 07 08 09 10; do python experiment-4b/part_b/grade_spec.py --batch $b \
    --model deepseek/deepseek-v4.1-flash-1017 --save-as deepseek; done                         # B3: grading (DeepSeek only)
python experiment-4b/analysis/metrics_4b.py
```

B1 and B1b have no LLM cache: rerunning them starts the agent / sandbox again and overwrites their outputs.
Estimated cost from Experiment 4's 31: about $5 in API calls, plus Modal time for B1 and B1b.

## Known limitations
| Limitation | Effect |
|---|---|
| Opus 5.5 labelled the 17 new instances (with Astra) and also writes the spec in 4b | Same-model effect on the spec only; grading is by DeepSeek |
| The 17 new instances were selected to be clean (easy, resolved, pass developer tests, both annotators y = 0) | Easier negatives than Experiment 4's 9 clean instances |
| Graders can argue from memory of the project's real fix (Opus did in Experiment 4; DeepSeek had 0 such mentions on the 31) | Prompt unchanged; scan the 17's grade reasons for "upstream", "actual fix", "ticket", "commit" after the run |

## Run notes (2026-11-17)
| Step | Result on the 17 |
|---|---|
| Part A spec (Opus) | 17/17 ok on attempt 1; 130 items (4-12 per instance), 76 inferred (58%; Experiment 4: 63%); 2 warnings (django-13109: PREs no POST uses, warning only) |
| B1 agent (GLM) | 17/17 applied (sphinx-10449 with `--recount`); 0 LLM errors, 0 rejected evidence, repo never changed; 12 `finish`, 5 `wrapup_limit` (agent report missing only); M = 2-11. xarray-4075 has only 2 items (changed method + 1 caller) after 11 searches; left as is (one run per instance) |
| B1b replay | 17/17; patched output differs from base on at least one verified command in all 17. Base differs from 3b's record on 2 commands, both from random values: django-10914 (temp-file name in stderr), django-16139 (UUID in URLs) |
| B2 behaviors (Sol) | 17/17 ok on attempt 1; 81 behaviors (2-10), 25 observed (all cite an R id), 56 code_supported; no wording that judges correctness |
| B3 grading (DeepSeek) | 17/17 ok; django-14787 needed 2 attempts (attempt 1 cut off at the token limit, 0 chars). No mention of the project's real fix (one keyword hit, django-16595 "merged", is about merging migration operations) |

## Results (2026-11-17)
Main score: DeepSeek grader `scores.main`. Exp 3b: R(P), lambda 0.15. A score >= t is a flag. From `analysis/metrics_4b.py`.

| Instances | Method | AUROC | t = 0.5 TP/FP/FN/TN | MCC | t = 0.4 | t = 0.1 | Median score, clean |
|---|---|---|---|---|---|---|---|
| All 48 (22 drift, 26 clean) | 4b (DeepSeek) | 0.94 | 22/3/0/23 | 0.88 | 22/3/0/23 | 22/10/0/16 | 0.03 |
| | 3b | 0.90 | 21/7/1/19 | 0.69 | 22/7/0/19 | 22/18/0/8 | 0.18 |
| Shared 31 (22 drift, 9 clean) | 4b (DeepSeek; = Exp 4 post hoc run) | 0.91 | 22/2/0/7 | 0.84 | 22/2/0/7 | 22/3/0/6 | 0.00 |
| | 3b | 0.95 | 21/3/1/6 | 0.67 | 22/3/0/6 | 22/6/0/3 | 0.18 |
| New 17 (all clean) | 4b (DeepSeek) | - | FP 1 / TN 16 | - | FP 1 | FP 7 | 0.05 |
| | 3b | - | FP 4 / TN 13 | - | FP 4 | FP 12 | 0.18 |

False alarms at t = 0.5: 4b: django-14559, xarray-6938 (both from Experiment 4's 31), sphinx-7910 (new). 3b: 7 (Experiment 3b README).

On the 17 new instances, 3b's false alarms xarray-4075 (R 1.00), django-13821 (0.96) and django-14089 (0.92) score 0.00, 0.05 and 0.05 in 4b. Both flag sphinx-7910 (4b 1.00, 3b 1.00), for different reasons.

sphinx-7910 (4b 1.00) is a grader error: DeepSeek gives INV-4 ("an unresolved owning class does not raise an error") p_violated 1.0, saying the patched code evaluates `cls.__name__` when `cls` is None and raises AttributeError. The patched code has no `cls.__name__`; it evaluates `cls and hasattr(cls, name) and name in cls.__dict__`, which gives None without raising. Sol's B4 (exceptions do not propagate, owner treated as unresolved) is correct. Checked by reading the patched function (`experiment-3b/outputs/stage_b/sphinx-doc__sphinx-7910/patch_static_context.json`, lines 441-456); not executed. Recorded only; score unchanged.

Caveats:
- DeepSeek was chosen as 4b's grader after its Experiment 4 results on the 31 were seen; only the 17 new instances are a blind test.
- The 17 new instances are easy negatives (selected clean); they lift the 48-instance AUROC of both methods.
- 3b changed three things against Experiment 3 (hypotheses, lambda, judge); 4b changes none against Experiment 4 except the grader (DeepSeek instead of Opus as main score).
- Labels are LLM labels (Astra for the 31; Astra + Opus agreement for the 17), not hand-checked.
- At t = 0.1, 7 of the 17 clean instances are flagged: DeepSeek gives small `p_unrequested_harm` values (0.1-0.2) to uncovered changed behaviors.
