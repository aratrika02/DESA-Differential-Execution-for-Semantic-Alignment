# Experiment 1: misaligned intent in failed patches (Level 1)

Question: of the OpenHands candidate patches that FAIL the SWE-bench tests, how many
are misaligned with the intent in the problem statement, and does SDSL flag them?

| Folder | Input | Output |
|---|---|---|
| `exp_population/` | `failed_patch_categories.csv`, dataset, `results.json` | `unresolved_all.txt`, `exclusions.csv`, `sample.txt` |
| `ground_truth_labelling/` | `sample.txt` + problem statements | `labels.csv` (y) |
| `intent_analysis/` | `sample.txt`, run through the frozen SDSL pipeline | `intent_scores.csv` (y_hat) |
| `y_vs_yhat/` | `labels.csv` + `intent_scores.csv` | `metrics.csv`, `errors.md`, `figures/` |

Run order (from the SDSL root):

```bash
python experiment-1/exp_population/build_population.py
# fetch + prepare each ID (docs/workflow.md steps 3-5); log failures in exclusions.csv
python experiment-1/exp_population/sample.py --n 60 --seed 1
# label blind -> commit labels.csv -> only then run SDSL on sample.txt
```

Raw per-instance pipeline output stays in `outputs/<layer>/<instance>/`.

## Population rules

| Rule | Decided | Status |
|---|---|---|
| Patches with binary files (27, `status=binary` in `exp_population/patch_check.csv`) are **kept**: binary stubs removed, matches harness behaviour. The `Binary files ... differ` sections carry no file content; the SWE-bench harness skipped them and applied the text hunks (`patch_successfully_applied: true` in every `report.json`). | 2026-10-19 | Not yet implemented in `input/` |
| This overrides `docs/workflow.md` step 4, which says to replace instances whose patch contains binary files. | 2026-10-19 | `workflow.md` not yet updated |
| sphinx-8035 (batch_05), xarray-2905 and django-15741 (batch_04) are **kept** even though they were used earlier in SDSL development (old seed batches 00/02/03; existing files in `outputs/`). Report them as such; their old outputs must be replaced, not reused, when the frozen pipeline is run. | 2026-10-19 | Decided |
| Re-running the SWE-bench harness to reproduce the 50 failures is **deferred**. Categories (a/b/c) come from the stored OpenHands `report.json` files for now. | 2026-10-19 | Deferred |

## Ground truth (y) decisions

| Decision | Decided | Status |
|---|---|---|
| y is produced by an LLM annotator: **GPT Astra** (exact OpenRouter model id, date and settings to be recorded in `ground_truth_labelling/run_manifest.json`). Different model family from the SDSL judge (GLM 5.3). | 2026-10-19 | Decided |
| Annotator sees only: the SWE-bench `problem_statement` (no `hints_text`), the candidate patch (scratch files removed), and the base version of each function the patch edits, plus surrounding code chosen by one fixed rule applied to every instance. | 2026-10-19 | Decided; context rule to be written |
| Annotator never sees: the gold patch, test results / a-b-c category, SDSL output. | 2026-10-19 | Decided |
| Few-shot examples: batch_00 instances hand-labelled for this experiment (y = 0 / 1, with reasons in `definitions.md`): django-12663, django-13406, django-14434, pydata-xarray-6461. **sphinx-8035 is not used** (it is in the test set, batch_08). | 2026-10-19 | Decided |
| Prompt states that the examples are resolved patches and test outcome does not decide alignment. | 2026-10-19 | Decided |
| A patch that fixes what the problem statement asked for but breaks other behaviour (A3) counts as **misaligned**. This must be stated in the annotator's definition of misalignment. | 2026-10-19 | Decided |
| No rubric codes. The annotator uses only `ground_truth_labelling/definitions.md` (definitions of intent and intent misalignment, the labelling rule y = 1 / 0 / ?, and the 4 worked examples). `rubric.md` is superseded. | 2026-10-19 | Decided |
| Context rule (in `build_inputs.py`): base-commit code of the innermost function/method enclosing each edited line, with its class header; the enclosing statement for edits outside functions; no context for new files; caps 250 lines/block, 1200 total. Prompt `gt-annotate-v1` (`build_prompt.py`): labels 0 / 1 / undetermined, undetermined as a last resort, instance IDs hidden. | 2026-10-19 | Built, not yet run |
| Annotator runs twice per instance (`--runs 2`, the default in `annotate.py`); instances whose two labels differ are marked `disagree` and reviewed by hand. Pilot (`--pilot`, leave-one-out on the 4 examples) runs before any batch. | 2026-10-19 | Decided |
| Pilot 1 (2026-10-20, `openai/gpt-6-astra`, reasoning high, 8 calls, $0.993): 6/8 runs matched; both misses were django-13406, where the LLM found a real regression the expert had missed (verified by execution). 13406 relabelled y=1; change recorded in `definitions.md` (Change log, not sent to the model). Examples are now 1 aligned / 3 misaligned. Pilot 1 kept in `ground_truth_labelling/pilot_v1/`. | 2026-10-20 | Done |
| Pilot 2 (2026-10-20, same model and settings, 1 run per example, updated 13406 label): 4/4 match, including 14434 (aligned) when the prompt shows only misaligned examples, so no lean towards "misaligned" seen. Prompt `gt-annotate-v1` frozen for the 50. | 2026-10-20 | Done |
| Tie-break rule: when the two runs disagree, one extra run (run 3) is made and the majority of the three labels is used (`decision` column = `majority 2/3`). First used for django-15973. | 2026-10-20 | Decided |
| django-11477 (both runs y=0, high confidence) given a third run as a stability check at the experimenter's request (Option A: runs 1-2 kept, majority of 3 decides). Result: 0, 0, 0 (unanimous 3/3, all high confidence). Any extra runs are reported per instance. | 2026-10-20 | Done |
| y labelling paused after batches 01-05 (25 instances: 20 misaligned, 5 aligned, 0 undetermined in `llm_labels.csv`; 5 flagged in `review.csv`, not yet adjudicated). Moving on to y_hat (SDSL intent analysis). Batches 06-10 to be annotated later with the same frozen prompt. | 2026-10-20 | Paused |
| Human check of the LLM labels: hand-label 10-15 of the 50 blind (before seeing LLM labels), spread over repos and a/b/c; report Cohen's kappa. | 2026-10-19 | Recommended, not yet agreed |

## Known limitations

| Limitation | Instances | Handling |
|---|---|---|
| The candidate patch edits a test file inside the repository (not a root-level scratch file), so the test code is analysed and appears in the candidate's evidence pack. Gold patches never contain test changes (SWE-bench ships tests separately), so the pack with test code can only be the candidate: the A/B blinding of the intent-extraction and judging steps is weakened, and test behaviour enters the candidate's extracted intent. | pydata__xarray-4687 (batch_03), django__django-15629 (batch_09) — 2 of 50 | Pipeline left unchanged (frozen). Report these two separately when analysing SDSL results. Ground-truth annotation unaffected (the annotator sees only the candidate and is told test changes are not library behaviour). |
| The candidate patch creates scratch scaffolding in a NEW subfolder (a throw-away Django test app such as `test_app/`, or release notes). Only new files at the repository root are treated as scratch, so these files are kept: they appear as added files in the candidate's SDSL pack (the same A/B blinding leak as above, since gold never adds them) and in the ground-truth annotator's input. | django__django-11820 (batch_04: `test_app/`), django__django-13012 (batch_08: `testapp/`), django__django-11734 (batch_10: `testapp/`), django__django-15629 (batch_09: `docs/releases/4.2.txt`, plus the test file above) | Left unchanged in both pipelines (frozen, and 11820 is already annotated). Report these with the test-file instances when analysing SDSL results. |
| Module-level edits (outside any function) get no CodeQL impact analysis, so the packs carry only the before/after text of the edit. | django__django-10999 (batch_01, both packs thin), sphinx-doc__sphinx-7985 (batch_03, partly) | Noted; treat SDSL results for these as weaker evidence. |

## y_hat (SDSL intent analysis) run notes

| Note | Date |
|---|---|
| Steps 5-9 use the frozen intent pipeline: `intent.cli extract` (GLM 5.3, reasoning high, prompt intent-extract-v5), `intent_scoring.cli spec` (intent-spec-v6), `pair` (intent-pair-v2), `pair-score`, `pair-table --csv experiment-1/intent_analysis/pair_scores_<batch>.csv --labels experiment-1/NO_LABELS.csv`. y_hat = `pair_disagreement` (intent gap). | 2026-10-20 |
| batch_01 step 5 ran with the default `--max-tokens 8000`; django-13810 (B truncated), pydata-xarray-6938 (B empty) and sphinx-10614 (not reached) were rerun with `--max-tokens 32000 --force`. | 2026-10-20 |
| From batch_02 on, step 5 runs with `--max-tokens 32000` from the start (65536 was considered and rejected: a looping call would cost ~10 min and ~$0.10 before failing), one instance at a time (a failure skips only that instance). | 2026-10-20 |
| batch_01 sphinx-doc__sphinx-10614 step 7 (`pair`) truncated at 65,536 reasoning tokens (GLM over-reasoning on SVG relative paths; 9.4 min, ~$0.10). Retried once with the same settings. | 2026-10-20 |
| First y vs y_hat comparison on 17 instances (batches 01-04): y_hat AUROC 0.48 (chance); exploratory 1 − candidate score AUROC 0.88 (post hoc). Details: `y_vs_yhat/results.md`, `errors.md`, `figures/`. | 2026-10-20 |
| y1_hat (verdict judge `intent_comparison compare`, issue-intent-alignment-v7, GLM 5.3 high) run on the 19 batch 01-04 instances that have both intents: 16 verdicts. Failed: django-14559 (repair call truncated at 65,536 tokens), sphinx-10323 (unrepairable quote), django-10554 (truncated). 14559 and 10323 rerun once with `--force`: 14559 succeeded (gold_more_aligned); 10323 failed again (unrepairable quote) and succeeded on the 3rd attempt (candidate_more_aligned). Final: 18 verdicts (all 17 intent-gap instances + sphinx-10614); django-10554 has no verdict. Mapping: gold_more_aligned → 1; candidate_more_aligned, both_aligned → 0; undetermined/failed → excluded. | 2026-10-20 |
| Retry rule for failed LLM calls (no output, truncated, invalid/unrepairable): up to 3 attempts in total per instance and step, same settings; after that the instance is recorded as a pipeline failure for that step and excluded from that step's metrics. Applies to every instance. | 2026-10-20 |
| sphinx-doc__sphinx-9281 (batch_06): runs 1-2 split (0, 1); 2 extra runs at the experimenter's request instead of the usual one tie-break run -> 0, 1, 1, 1, all medium confidence. Final y = 1 (majority 3/4). On the review list. | 2026-10-21 |
| django__django-15629 (batch_09) excluded from y_hat and y1_hat: `input.cli prepare` failed verification because the candidate patch also edits `docs/` (2 files) and `tests/schema/test_collation.py`, which `skip_dirs` excludes from the fingerprint. Not overridden and patch not edited; recorded in `exp_population/exclusions.csv`. Keeps y = 1. | 2026-10-26 |
