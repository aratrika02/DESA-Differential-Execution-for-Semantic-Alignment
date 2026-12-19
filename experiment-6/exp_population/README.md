# Experiment 6: population

78 instances in 17 batch files (`batches/batch_00.txt` ... `batch_16.txt`): the 48 instances of
experiment 4b (batches 00-10, copied unchanged) and 30 new instances (batches 11-16, version 3).
Candidate patches: OpenHands CodeAct 2.1 with Claude 3.5 Sonnet (SWE-bench submission 20241029).

| Batches | Instances | Source |
|---|---|---|
| `batch_00` - `batch_10` | 48 | `experiment-4b/exp_population/batches/`, copied byte for byte. Labels: `labels_batches_00-10.csv` (copy of `experiment-4b/exp_population/labels.csv`; 22 drift / 26 clean) |
| `batch_11` - `batch_16` | 30 | Version 3 (`build_batches_11-16.py`): 7 kept from version 1 + 15 from the keep list + 8 hard unresolved. Labels: `labels_batches_11-16.csv` |

## Files

| File | What it is |
|---|---|
| `build_pool.py` | Builds `pool.csv`: every django / xarray / sphinx instance in SWE-bench Verified that is not in experiment-4b batches 00-10, with its patch checks |
| `pool.csv` | 249 rows, one per instance; `status = ok` marks the 195 usable ones |
| `make_batches.py` | Draws batches 11-15 version 1 from `pool.csv` into `archive_batches_11-15_v1/` (step 1) |
| `replace_instances.py` | Swaps instances out of batches 11-15 version 1 in three rounds (step 2) |
| `build_batches_11-15.py` | Builds batches 11-15 version 2 into `archive_batches_11-15_v2/` |
| `build_batches_11-16.py` | Builds batches 11-16 version 3 in `batches/` (current) |
| `list_unseen.py`, `make_keep_list.py` | Unseen medium/hard instances (`unseen_medium_hard.csv`) and the keep list (`keep_list.csv`) |
| `labels_batches_00-10.csv` | Labels of batches 00-10, copied from experiment 4b |

Rebuild (from the SDSL root; deterministic, no model calls, checked 2026-12-13 to reproduce the batch files exactly):

```bash
python experiment-6/exp_population/build_pool.py
python experiment-6/exp_population/make_batches.py --seed 0
python experiment-6/exp_population/replace_instances.py --seed 0      # version 1 -> archive_batches_11-15_v1/
python experiment-6/exp_population/make_keep_list.py                # reads the unseen_medium_hard.csv snapshot
python experiment-6/exp_population/build_batches_11-15.py             # version 2 -> archive_batches_11-15_v2/
python experiment-6/exp_population/build_batches_11-16.py             # version 3 -> batches/ (uses the labels)
```

`unseen_medium_hard.csv` is a snapshot from `list_unseen.py`, run once on 2026-12-13 before the keep list was labelled. Do not rerun it to rebuild: the keep-list instances now have annotator runs and sit in batch files, so it would exclude them.

## Pool (`build_pool.py`, `pool.csv`)

| Step | Count |
|---|---|
| django / xarray / sphinx instances in SWE-bench Verified | 297 |
| minus experiment-4b batches 00-10 | 249 |
| no patch generated (`no_patch`) | -4 |
| only new files at the repository root (`scratch_only`: django-13513, django-16256) | -2 |
| patch contains binary files (`binary`; includes django-13807, a ~490-file diff with no SWE-bench outcome) | -29 |
| textually equal to the gold patch (`gold_equivalent`; 18 django, 1 sphinx, all resolved) | -19 |
| patch does not apply | 0 |
| **usable (`status = ok`)** | **195**: 100 resolved, 95 unresolved |

Usable per repo: django 162 (85 resolved / 77 unresolved), xarray 14 (9 / 5), sphinx 19 (6 / 13).

Checks:
- Patch source: PatchDiff's copy of the OpenHands run (`all_preds.jsonl`), as in experiment 3b. Resolved / unresolved from `cache/<submission>/results.json`.
- Cleaning: new files at the repository root are removed (experiment 1 rule).
- Applies: `git apply --check` on the base-commit versions of the touched files, strict first, then one retry with `--recount` (no fuzz), as in experiment 1's `check_apply.py`.
- Gold-equivalent: candidate and gold change the same files with the same added and removed lines (whitespace-normalised, blank lines ignored). Textual check only: a patch that behaves like gold but is written differently counts as usable.
- Other columns (not used for selection): `dev_test_fail` (in PatchDiff's developer-test failures, `RQ1_OpenHands_runall.json`), `test_or_doc_files` (edits inside test or docs folders), `difficulty`.

## Batches 11-16 (version 3)

Built by `build_batches_11-16.py` from `kept_11-15.csv` (7), `labels_keep_list.csv` (15) and the 8 instances of
`labels_hard_unresolved_10.csv` that Opus also labelled, in that order, 6 batches of 5. 30 instances:
18 resolved (3 drift, 15 aligned), 12 unresolved (11 drift, 1 aligned); 19 medium, 11 hard; 25 django, 3 sphinx,
2 xarray. None in experiment-4b batches 00-10.

| Batch | Drift (y = 1) | Aligned (y = 0) |
|---|---|---|
| `batch_11` | django-12262 (U), django-14053 (U), django-16032 | django-14122, django-13590 |
| `batch_12` | django-12708, sphinx-9461 (U), sphinx-11510 (U) | django-11740, django-14238 |
| `batch_13` | - | xarray-3305, xarray-3677, sphinx-10466, django-16493, django-16527 |
| `batch_14` | - | django-14017, django-10973, django-12155, django-15731, django-11815 |
| `batch_15` | django-11211, django-11138 (U), django-13344 (U) | django-16136, django-11400 (U) |
| `batch_16` | django-14011 (U), django-11885 (U), django-12325 (U), django-16263 (U), django-16560 (U) | - |

U = unresolved; all others resolved. Labels: Astra and Opus 5.5 agree (1 run each), except sphinx-11510 and
django-14011 (Astra drift, Opus aligned; Astra kept by the owner).

Earlier versions: `archive_batches_11-15_v1/` (25 instances, `make_batches.py` + `replace_instances.py`) and
`archive_batches_11-15_v2/` (22 instances, `build_batches_11-15.py`); those scripts now write only to their archive.

## Decisions

| Decision | Decided | Status |
|---|---|---|
| New instances come only from django, xarray and sphinx, and never from experiment-4b batches 00-10. | 2026-12-13 | Done |
| Patches containing binary files are excluded, consistent with experiment 1's `sample.py` (status = ok only). Not stripped and kept. | 2026-12-13 | Done |
| Patches textually equal to gold are excluded. | 2026-12-13 | Done |
| 25 new instances in 5 batches of 5, numbered on from experiment 4b (11-15); 80% resolved, 20% unresolved, 4 + 1 per batch. | 2026-12-13 | Done |
| Each batch should hold one resolved patch that fails developer tests (`make_batches.py`: 1 resolved failing developer tests + 3 resolved + 1 unresolved, each group drawn at random with seed 0). The pool has only 5 such patches, all from the preliminary study (`seeds/intent_scoring_eval.txt`, hand-labelled drift), so all 5 were drawn. | 2026-12-13 | Done, then partly replaced (next row) |
| 4 of those 5 replaced by resolved patches that pass developer tests (`replace_instances.py`, seed 0, same batch): django-11292 and django-13933 (Astra label 0 conflicts with the hand label; dropped from experiment 2), django-15268 (Astra 0, Opus 1, hand label drift; dropped from experiment 3b), pydata-xarray-4629 (drift lies outside the edited function the annotator sees; dropped from experiment 3b). Replacements: xarray-4629 -> django-15467 (batch_12), django-11292 -> django-15916 (batch_13), django-13933 -> django-11179 (batch_14), django-15268 -> django-13741 (batch_15). Result: 1 of 20 resolved patches fails developer tests (django-7530), not 5. | 2026-12-13 | Done |
| Round 2 (`replace_instances.py`): django-16819 and django-13741 replaced after the annotator inputs were built. django-16819: the patch only adds methods between existing ones, so the frozen context rule gives the annotator no base code. django-13741: the patch also edits a docs file and a test file. Replacements must be resolved, pass developer tests, have no test or docs edits and get at least one base-context block; candidates shuffled with seed 1 (`--seed` + 1), first that pass are used: django-16819 -> django-14238 (batch_14), django-13741 -> django-13028 (batch_15). | 2026-12-13 | Done |
| Round 3 (`replace_instances.py`): the split changed from 20 resolved / 5 unresolved to 13 / 12 (the owner wanted an equal split; 25 cannot split evenly). 7 resolved removed at random (seed 2, `--seed` + 2), without looking at the Astra labels already collected; django-7530 kept as the only resolved patch that fails developer tests. Removed: django-13670 (b11), django-13089 (b12), django-12143 (b13), django-13401 and django-11179 (b14), django-16662 and django-16145 (b15). Added 7 unresolved (status ok, no test or docs edits, at least one base-context block; seed 3; django-13012 skipped for no base context): django-15741 (b11), django-14631 (b12), django-16642 (b13), django-13794 and django-15863 (b14), django-13112 and django-12039 (b15). | 2026-12-13 | Done |
| Kept subset of batches 11-15 (owner, 2026-12-13): the 7 instances rated "15 min - 1 hour" on which Astra and Opus 5.5 agree, excluding django-7530 (hand label conflicts with both annotators) and django-11790; written to `kept_11-15.csv` with their agreed labels: drift django-12262, django-14053, django-16032; aligned django-14122, django-13590, django-11740, django-14238. Batch files left unchanged. | 2026-12-13 | Done |
| Keep list (owner, 2026-12-13; `make_keep_list.py` -> `keep_list.csv`), from `unseen_medium_hard.csv` (`list_unseen.py`: usable instances not looked at so far, medium or hard difficulty). Named by the owner: django-12708, sphinx-9461, sphinx-11510, pydata-xarray-3305 (owner wrote "305"), pydata-xarray-3677, sphinx-10466. Plus 10 resolved medium django instances at random (seed 0; no test or docs edits; at least one base-context block; django-13516 skipped for no base context): django-16493, 16527, 14017, 13343, 10973, 12155, 15731, 11815, 11211, 16136. 16 instances: 14 resolved, 2 unresolved. Not yet in batch files. | 2026-12-13 | Done |
| Keep list after labelling (owner, 2026-12-13): django-13343 dropped (Astra drift, Opus aligned); sphinx-11510 kept with Astra's label, drift (Opus said aligned, medium confidence); the other 14 kept with the label Astra and Opus agree on. `keep_list.csv` now holds 15 instances (`make_keep_list.py`, DROP); labels in `labels_keep_list.csv`. | 2026-12-13 | Done |
| Batches 11-15 replaced (version 2, owner): version 1 removed (files moved to `archive_batches_11-15_v1/`); new batches 11-15 = the 7 kept instances (`kept_11-15.csv`) + the 15 keep-list instances (`labels_keep_list.csv`), 22 in total, built by `build_batches_11-15.py`. | 2026-12-13 | Done |
| Batches 11-16 (version 3, owner): the 8 hard unresolved instances that Opus also labelled added to the 22 of version 2, 6 batches of 5 (`build_batches_11-16.py`); version 2 moved to `archive_batches_11-15_v2/`. django-13449 and django-15957 (Astra only) are not in a batch. | 2026-12-13 | Done |
| Repo balance was not enforced; batches 11-15 are 23 django / 2 sphinx / 0 xarray. | 2026-12-13 | Open: add an xarray instance if wanted |

## Notes on the new instances

| Instance | Note |
|---|---|
| django-15741 (batch_11) | In the experiment 1 sample (batch_08; Astra 0, 2 runs) and used earlier in SDSL development (old seed batches; experiment 1 README). Earlier outputs must not be reused. Relabelled here with the experiment 6 settings. |
| django-7530 (batch_11) | From the preliminary study (`seeds/batch_06_intent.txt`, `seeds/intent_scoring_eval.txt`); hand label drift in `docs/results.md`. Used in SDSL development, so earlier outputs for it must not be reused. Astra labelled it aligned; the hand label (drift, y = 1) is used for now (decided 2026-12-13, see `../ground_truth_labelling/README.md`). |
| django-12262 (batch_11) | Candidate patch adds a scratch Django project in a new `test_project/` subfolder (7 files). Only new files at the repository root count as scratch, so these are kept: same case as django-11820 (`test_app/`) in the experiment 1 README. |
