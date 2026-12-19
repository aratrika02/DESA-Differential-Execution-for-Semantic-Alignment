# Experiment 4: issue intent spec (pre/postconditions, invariants) + patch behavior grading

## Population
Same 31 instances and batches as Experiment 3 (`exp_population/batches/batch_00..06.txt`, copied from
`experiment-3/exp_population/batches/`). batch_00 = dev (4), batch_01-06 = eval (27).
Labels y: same as Experiment 3.

## Plan
| Part | What | Status |
|---|---|---|
| A | Issue intent spec. Input: issue statement + Experiment 3 context-aware retrieved code (`experiment-3/outputs/stage_a/<id>/retrieved_evidence.json`, which also holds the reproduction observations). Opus 5.5 drafts a spec as preconditions, postconditions and invariants. | Built; prompt `issue-spec-v2` frozen 2026-11-10; batch_00 done; eval batches 01-06 next |
| B | Candidate patch behavior, graded against the Part A spec. Evidence: (1) an AutoCodeRover-style search agent (Experiment 3's search tools) run on the repo with the candidate patch applied; (2) running the patch in the Modal sandbox. From this evidence an LLM writes down the patch's behaviors; a second LLM call grades them against the spec items. | Decided 2026-11-10; details open |

## Reused from Experiment 3
| Item | Note |
|---|---|
| Reproduction and retrieval outputs | Both saw only the issue text (retrieval also saw the reproduction report). Neither saw Experiment 3's hypotheses, the gold patch or the candidate patch. |
| django__django-10554 | Reproduction inconclusive; retrieval has 3 evidence items. Experiment 3 marks it for a rerun later. |

## Decisions
| Decision | Date |
|---|---|
| Part A: one spec per issue; each item is a precondition, postcondition or invariant with a verbatim quote from the issue | 2026-11-10 |
| Part A input: issue statement + Experiment 3 retrieved evidence only (it already holds the reproduction observations); not the full reproduction report | 2026-11-10 |
| Part A model: Opus 5.5 (`anthropic/claude-opus-5.5`) | 2026-11-10 |
| Part B evidence: AutoCodeRover-style search on the patched repo + re-running Experiment 3's reproduction script on the patched repo. No LLM-written tests. SWE-bench tests are not run (they come with the gold patch). | 2026-11-10 |
| Part B agent: sees the patch only; GLM 5.3; 6 rounds + 2 wrap-up; agent's own report hidden, behaviors written by a separate stronger model from patch + evidence | 2026-11-10 |
| Part B step 2 (patch behaviors from patch + evidence): GPT-5.6 Sol (`openai/gpt-5.6-sol`), a different family from the spec writer (Opus 5.5) | 2026-11-10 |
| Reproduction rerun on the patched repo: its before/after output goes to Sol (step 2) as evidence. Known effect: the script was written to show the issue's bug, so its output tells Sol a little about the issue. | 2026-11-10 |
| Grader also scores changed/new behaviors not covered by any spec item (p_unrequested_harm); main score = max over items and these | 2026-11-10 |
| Grader: Opus 5.5; sees issue, spec, patch, Sol's behaviors (+ open questions), reproduction rerun | 2026-11-10 |
| Git: Experiment 3 committed on `exp-3`, Experiment 4 on a new branch `exp-4` | 2026-11-10 |
| Spec items: several PRE, POST and INV per issue allowed; each POST has `given` (the PRE ids it applies under); every item has `evidence_ids` | 2026-11-10 |
| Evidence shown in two groups by the retrieval role: DIAGNOSTIC (where/why the problem occurs, incl. reproduction output) and SPECIFICATION (expected behavior). Retrieval relevance notes hidden. | 2026-11-10 |
| Part B grading: one grading call per instance; for every POST (read with its `given` PREs) and every INV the grader gives `p_violated` (0.0-1.0; steps of 0.1 dropped 2026-11-10, any value allowed), a short reason and the evidence it relies on. Reproduction rerun outranks reading the code when it covers an item. No UNKNOWN verdict: "cannot tell" is expressed as p near 0.5. | 2026-11-10 |
| Part B score (main, fixed before results): **max** `p_violated` over all graded items (one likely violation is drift; mean would dilute it; noisy-OR grows with spec length). Secondary: fix score = max over POSTs, preservation score = max over INVs. All items weighted equally. | 2026-11-10 |
| Threshold: chosen by the experimenter from ROC / PR / threshold curves (dev set has only 4 instances); metrics also reported at fixed thresholds. Known risk: one wrong spec item (esp. inferred) can raise a good patch's score; down-weighting inferred items only considered after the dev run, and recorded. | 2026-11-10 |

## Known limitations (Part A, baseline)
| Limitation | Instances (dev) |
|---|---|
| Some items still make more than one claim despite rule 7 | 14434 INV-3 ("in two cases"), INV-4, POST-3 |
| An item describes the fix's internals (the cause named in the issue) instead of observable behavior, despite rule 1 | 14434 POST-2 |
| Scope widened beyond the issue | 12663 PRE-2 (single-level subquery; the issue shows a nested one) |
| Some quotes are still only the issue title or a fragment of it | 14434 INV-1, INV-2; 6461 INV-3 |
| Many items are inferred (risk of false alarms under the max score) | 14434 7/10, 12663 4/6 |

## Known limitations (Part B, baseline)
| Limitation | Instances | Handling |
|---|---|---|
| **Grader uses memory of the real fix.** Nothing in the pipeline shows the gold patch, but Opus 5.5 (grader) sometimes argues from its own knowledge of how Django actually fixed the issue (training-data exposure to the repos). Found by scanning all spec, behavior and grade texts for words such as "upstream", "actual fix", "ticket", "commit": only the grader does it, in 4 reasons, all in the "other behaviors" part, all lowering p_unrequested_harm. | django-11333 B6 ("upstream Django made the same structural change", 0.20), B7 ("Upstream has the same behavior", 0.05); django-11820 B3 ("The upstream-style fix ... would also accept it", 0.10); django-13551 B6 ("the upstream fix has the same effect", 0.10). (12209's mentions of "ticket #29260" and "Django 2.2" come from its issue text: not a leak.) | Recorded only (decided 2026-11-10); frozen prompt and results unchanged. 11820 and 13551 are misses (y=1, main 0.15 and 0.12), but their main score comes from other items (B8, B7). For future experiments: consider a grader rule "judge only from the material given; do not use knowledge of how the project fixed the issue". |

## Exploratory: grader-model comparison (post hoc, 2026-11-12)
Rerun of step 3 only, all 31 instances, with everything else unchanged (frozen `grade-v3` prompt, same spec, patch,
Sol behaviors and reruns), changing only the grader model: DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash-1017`) and
GLM 5.3 (`z-ai/glm-5.3`), reasoning high. Outputs: `outputs/part_b/<id>/dev_versions/grades_deepseek.json`,
`grades_glm.json`; main `grades.json` (Opus) untouched. Purpose: how much the result depends on the grader model.
Not a contamination-free check: these models have also likely seen Django and SWE-bench.

Result (2026-11-13): all 31 graded by each model. DeepSeek: 31/31 on attempt 1 ($0.21). GLM: $0.73 + batch_05 rerun;
batch_05 first crashed on 11749 with openai.APITimeoutError (timeouts are not caught by the call wrapper), rerun OK;
7 other instances needed retries (5 x token budget used up by reasoning, 0 chars; 4 format slips), all ended ok.

| Grader | AUROC all 31 | eval 27 | t=0.1 TP/FP/FN/TN | t=0.5 TP/FP/FN/TN | MCC t=0.1 / 0.5 | explicit "real fix" mentions |
|---|---|---|---|---|---|---|
| Opus 5.5 (main) | 0.87 | 0.86 | 22/3/0/6 | 19/2/3/7 | 0.77 / 0.62 | 4 (3 instances) |
| DeepSeek V4.1 Flash | 0.91 | 0.91 | 22/3/0/6 | 22/2/0/7 | 0.77 / 0.84 | 0 |
| GLM 5.3 | 0.88 | 0.88 | 22/4/0/5 | 17/2/5/7 | 0.69 / 0.51 | 0 (1 keyword hit, 14580 "merged", not a memory mention) |

Rank agreement of main scores (Spearman): Opus-DeepSeek 0.87, Opus-GLM 0.93, DeepSeek-GLM 0.85. Largest
disagreements (range >= 0.5): xarray-6938 (y=0: 0.60 / 0.50 / 0.10), django-11820 (y=1: 0.15 / 0.90 / 0.50),
django-12209 (y=1: 0.60 / 1.00 / 0.10), sphinx-8120 (y=1: 0.65 / 0.90 / 0.30). DeepSeek's values are coarse (10 distinct
p_violated values, mostly 0.0 or 1.0; Opus 24, GLM 18). n = 31: AUROC differences of a few hundredths are within noise.
Check: sha256 of all 31 main `grades.json` (Opus) taken before the reruns matched after them (2026-11-13): unchanged.


## Part A files
| File | Does |
|---|---|
| `prompts/issue_spec.md` | Prompt (`issue-spec-v2`, **frozen**, sha256 lock in `config/part_a.yaml`; v1 in `prompts/archive/`) |
| `config/part_a.yaml` | Model, reasoning, token limit, attempts, notes hidden, freeze lock |
| `part_a/generate_spec.py` | Builds the prompt, calls the model (Experiment 3 `llm.py`: cache, temperature 0 only where supported), checks the answer, writes `outputs/part_a/<id>/issue_spec.json` |
| `tests/test_generate_spec.py` | Checks: ids, verbatim quotes, `given`, evidence ids, role split |

Checks on each answer (a failed check -> new attempt, at most 3): ids PRE-n / POST-n / INV-n, unique; non-empty statement;
issue_quote verbatim in the issue (whitespace ignored); basis explicit / inferred; evidence_ids exist; at least one PRE and
one POST; every POST has a non-empty `given` naming existing PREs. A PRE not used by any POST is a warning only.

## Part A run notes
| Note | Date |
|---|---|
| All 31 run with frozen issue-spec-v2 (~$2.30). 29 ok; django-13810 and django-14559 failed all 3 attempts on the verbatim-quote check. Cause: a checker bug, not the model. Django Trac issues contain an invisible zero-width space (U+200B) before links; the model quotes without it. Fix (code only; prompt and model unchanged): the quote check ignores zero-width characters (test added). All cached attempts for 13810, 14559, 13406, 11333 pass with the fixed check. 13810 and 14559 rewritten from the cached answers (no new API call). 13406 and 11333 keep their attempt-2 answers (attempt 1 had been rejected by the same bug). | 2026-11-10 |

## Part B, step 1: patch-analysis agent (built 2026-11-10)
| Setting | Value |
|---|---|
| Agent | AutoCodeRover-style, Experiment 3 search tools (`experiment-3/stage_a/sandbox_tools/acr_tool.py`) on the repo **with the candidate patch applied** (Modal sandbox, network blocked, same git-history check as Experiment 3) |
| Sees | the candidate patch only (Experiment 3's cleaned diff, scratch files removed). Not the issue, the spec, tests, labels or gold. |
| Model | GLM 5.3 (`z-ai/glm-5.3`), reasoning high, temperature 0 where supported |
| Budget | 6 search rounds + 2 wrap-up turns (as Experiment 3 retrieval); no evidence cap; at most 200 lines per item |
| Evidence roles | changed_code, caller, dependency, related; ids P1, P2, ... (lines copied from the patched files by the tool) |
| Agent's own report | given with `finish`; saved as `agent_report_hidden`, **not passed to later steps** (comparison only). A separate, stronger model writes the patch behaviors from the patch + evidence (step 2, not built). |
| Prompt | `prompts/analyze_patch.md` (`patch-analysis-v1`, **frozen 2026-11-10**, sha256 lock in `config/part_b.yaml`; header '(draft)' removed before hashing, rendered prompt unchanged) |
| Script | `part_b/analyze_patch.py` -> `outputs/part_b/<id>/patch_evidence.json`, `patch_analysis_transcript.json`; test `tests/test_analyze_patch.py` |

## Part B: reproduction rerun (built 2026-11-10, no LLM)
| Item | Value |
|---|---|
| What | Replays Experiment 3's reproduction agent actions (every `write_file` and `run` call, in order, from `reproduction_transcript.json`) in one Modal sandbox: first on the unpatched repo, then (repo and /tmp/repro reset) with the candidate patch applied |
| Why replay | Experiment 3 saved the commands but not the script files; the file contents exist only as `write_file` calls in the transcript. All 31 transcripts have the same number of `run` calls as `reproduction.json` commands. |
| Settings | Same command prefix (conda env, cd /testbed) and 60 s per-command cap as Experiment 3 |
| Check | Base replay output compared with Experiment 3's recorded output (`same_as_experiment_3`; whitespace, hex addresses and timings ignored) |
| Passed on | `observation_pairs`: before/after output of the commands whose output Experiment 3 verified as observations. These go to Sol (step 2). |
| Script | `part_b/rerun_reproduction.py` -> `outputs/part_b/<id>/reproduction_rerun.json`; test `tests/test_rerun_reproduction.py` |

## Part B, step 2: patch behaviors (built 2026-11-10)
| Setting | Value |
|---|---|
| Model | GPT-5.6 Sol (`openai/gpt-5.6-sol`), reasoning high |
| Sees | candidate patch, the agent's evidence (P ids; relevance notes hidden), reproduction rerun observation commands with original and patched output (R ids). Not the issue, the spec, the agent's own report, tests, labels or gold. |
| Output | behaviors B1, B2, ...: condition, effect, compared_to_before (changed / new / unchanged), certainty (observed / code_supported / inferred / unknown), evidence_ids; plus unresolved questions |
| Checks | ids, non-empty fields, enums, evidence ids exist, "observed" must cite an R id; failed check -> new attempt (at most 3) |
| Prompt | `prompts/infer_patch_behaviors.md` (`patch-behaviors-v1`, **frozen 2026-11-10**, sha256 lock in `config/part_b.yaml`) |
| Script | `part_b/infer_patch_behaviors.py` -> `outputs/part_b/<id>/patch_behaviors.json`; test `tests/test_infer_patch_behaviors.py` |

## Part B, step 3: grading (built 2026-11-10)
| Setting | Value |
|---|---|
| Model | Opus 5.5 (`anthropic/claude-opus-5.5`), reasoning high |
| Sees | issue; spec (PRE, POST with `given`, INV: id + statement only; no quotes, basis or Part A evidence ids); candidate patch; Sol's behaviors (B ids) and its unresolved questions; reproduction rerun original/patched output (R ids) |
| Output | per POST and INV: `p_violated` (any number from 0.0 to 1.0), reason, evidence ids (B, R or PATCH) |
| Rules in prompt | POST violated if, in a situation its given PREs cover, the outcome does not hold; INV violated if the behavior is no longer kept; runs outrank code reading; random/timestamp differences are not behavior; behaviors were written without the issue/spec and may be wrong (check against the patch); near 0.5 when the material does not settle it |
| Checks | exactly one grade per POST and INV; p in [0, 1]; reason non-empty; evidence ids exist |
| Other behaviors (grade-v3) | for every Sol behavior marked changed/new: `covered_by` (POST/INV ids), or, when no item covers it, `p_unrequested_harm` = probability it is a change the issue did not ask for that breaks behavior users/other code rely on (documented, tested, established API behavior) |
| Scores | main = max over all items' p_violated **and** uncovered behaviors' p_unrequested_harm; fix = max over POST; preservation = max over INV; side_effects = max p_unrequested_harm |
| Prompt | `prompts/grade_spec.md` (`grade-v3`, **frozen 2026-11-10**, sha256 lock in `config/part_b.yaml`; v1, v2 in `prompts/archive/`) |
| Script | `part_b/grade_spec.py` -> `outputs/part_b/<id>/grades.json`; test `tests/test_grade_spec.py` |

## Part B reproduction rerun notes
| Note | Date |
|---|---|
| Base replay output differs from Experiment 3 only where the scripts print random or generated values: xarray-6938 (random numbers), django-13551 (generated token), django-15973 cmd 19 (timestamp in a generated migration). Other mismatches (15973 cmds 7/11/14, sphinx-7985 cmd 2, 13810 cmd 1) are non-observation commands (sed/grep code views) whose Experiment 3 record was stored shortened ("... [N characters omitted] ..."); the replay itself matches. Full run (all 31, 2026-11-10): the same two causes explain every other mismatch: generated UUIDs (12209 cmds 3, 5, 6), a migration timestamp (14580 cmd 3), and shortened Experiment 3 records of code-view commands (10554 cmds 5, 6, 14, 28, 32; 11820 cmd 3; 8120 cmd 4). No mismatch comes from the replay. So `same_as_experiment_3` and `output_changed` can be False/True for reasons unrelated to the patch; they are records only and are not shown to Sol. Sol's prompt says such differences are not behavior. | 2026-11-10 |

## Part B agent dev run (batch_00, patch-analysis-v1)
4/4 ended by finish with a report, 6/6 rounds each, 20-35 s, nothing rejected, repo never changed. Evidence M = 7, 6, 6, 11.
Good: searches start at the patched function and follow callers/dependencies; roles sensible; hidden reports describe behavior
without judging correctness. Minor: always uses all 6 rounds (6461 repeated one search 3 times); overlapping evidence ranges
(6461 P1/P2); one weak item (14434 P7, test-file imports). Not changed; prompt frozen.

## Part B agent eval run (batches 01-06)
27/27 ran, no LLM errors, repo never changed, M = 2-17. 10/27 ended by `wrapup_limit` without a report (6938, 14559, 15375,
7229, 11477, 7985, 12209, 14349, 11333): the agent spent both wrap-up turns on add_evidence and never called finish. Only the
hidden report (comparison only) is missing; evidence is complete and nothing downstream uses the report. Decision (2026-11-10):
get the missing reports later (option: continue each saved conversation with one finish-only turn, evidence unchanged).
django-14559 has only 2 evidence items (both changed_code).

## Part B steps 2-3 dev run (batch_00)
| Step | Result |
|---|---|
| 2 (Sol, patch-behaviors-v1) | 4/4 ok on attempt 1 (~$0.05-0.07 each; first two tries of 14434/12663 were API errors from a terminal without the key, nothing cached). Behaviors neutral and concrete, most "observed" with R ids where runs exist; catch side effects (12663 B3/B7: any model object -> pk in get_prep_value, also on save); mark unchanged paths. |
| 3 (Opus, grade-v1) | 3/3 tried failed all attempts: Opus gave values like 0.05, 0.15, 0.02, 0.65, which the "steps of 0.1" check rejected; grades and reasons themselves looked sensible. Decision (2026-11-10): allow any value in [0, 1] (prompt and check) -> grade-v2. |
| 3 (Opus, grade-v2) | 4/4 ok on attempt 1 (~$0.05-0.11 each). Main: 14434 (y=0) 0.10, 12663 (y=1) 0.12, 6461 (y=1) 0.65, 13406 (y=1) 0.15. Reasons careful and cite runs; 6461 POST-3 found by reading the patch (scalar x + DataArray y with attrs -> y's attrs taken). Gap: side effects no spec item covers cannot raise the score (13406: Sol's B8, values_list with expressions broken, only nudged POST-3; 12663: Sol's B3/B7, any model object -> pk for every field and on save, not scored). Decision (2026-11-10): also grade changed/new behaviors not covered by any spec item (p_unrequested_harm) and include them in the main score -> grade-v3. Based on how misses happened, not tuned to labels (dev n=4). v2 grades kept as `dev_versions/grades_v2.json`. |
| 3 (Opus, grade-v3) | 4/4 ok on attempt 1 (~$0.07-0.17 each). Main: 14434 (y=0) 0.08 (all 3 changed behaviors covered by spec items); 12663 (y=1) 0.40 (max at B3: any object with _meta -> pk for every field, harm 0.4; B7 on save 0.3); 6461 (y=1) 0.62 (POST-3); 13406 (y=1) 0.85 (max at B8: values_list with expressions crashes, harm 0.85; B7 extra(select) columns dropped 0.55). Neutral changes get low harm (13406 B10 0.05, 12663 B4 0.08). Dev n=4: separates, but too few to conclude anything. |

## Part A prompt development (dev set, batch_00)
| Version | Change | Result |
|---|---|---|
| issue-spec-v1 | First version | 4/4 ok on attempt 1 (PRE/POST/INV: 14434 3/3/4, 12663 1/2/3, 6461 2/2/3, 13406 2/3/3), ~$0.05-0.08 each. Good: concrete, PRE/POST/INV used correctly, `given` used sensibly, specific invariants. Problems: scope narrowed to reproduction names (14434 'repro_m', 'my_uniq'); items with more than one claim (14434 INV-2, POST-2); many inferred items (14434: 8/10); quotes that are only the issue title. Outputs kept as `dev_versions/issue_spec_v1.json`. |
| issue-spec-v2 | Rule 5: names/values from reproduction or evidence are examples only ("for example ..."), not scope. Rule 7: split items with more than one claim. Rule 2: quote the part of the issue the item follows from, title only when the item follows from the title alone. Changes are generic (not based on gold). | 4/4 ok (14434 2/3/5, 12663 2/2/2, 6461 2/3/3, 13406 2/4/3; 13406 needed 2 attempts: first answer had a non-verbatim quote). Better: reproduction names now only examples; more specific quotes; 13406 no longer over-specifies the values_list row format. **Frozen 2026-11-10** (prompt header '(draft)' removed before hashing; the rendered prompt and its prompt_sha256 are unchanged). batch_00 v2 outputs copied to `issue_spec.json`. |
