# DESA handoff: how the semantic-drift screening pipeline works, what was decided, and where things stand

Written 2026-12-13 for whoever picks this up next. Everything below refers to the SDSL root
(`~/Documents/Rutgers/SnR/SDSL`, branch `desa`). `desa/README.md` is the running build log (more detail per module,
in the order things were built); this file is the overview. The project doc `claude/desa-phase1-decisions.md`
(claude.ai Project "semantic drift screener") holds the same decisions in table form.

---------------------------------------------------------------------------------------------------------------------

## 1. What the project is trying to do

An AI coding agent is given a GitHub issue and writes a patch (the **candidate**). The patch may fix the issue, or it
may **drift**: do something other than what the issue asked (wrong rule, too narrow, too broad, breaks existing
behaviour). DESA tries to flag drift automatically, by:

1. writing executable tests of the issue's intended behaviour, each with an **answer key** (what a correct fix must
   and must not do), checked on the unfixed code first;
2. running those tests on the unfixed code, the reference fix and the candidate, under our own tracer;
3. judging the candidate two separate ways: **deterministic rules** (code only) and **LLM judges** (models reading
   the traces / the patch). The two are reported separately (owner decision).

Hypothesis being tested: drift can be caught from execution behaviour (test outcomes and traces), not only from
reading the patch.

---------------------------------------------------------------------------------------------------------------------

## 2. Words used throughout

| Term | Meaning |
|---|---|
| Instance | One SWE-bench Verified task (e.g. `django__django-14434`): a repo at a base commit + an issue |
| Buggy | The repo at the base commit, no patch |
| Gold | The real fix from the project's pull request (SWE-bench `patch` field). **Grader-side only**: never shown to any agent |
| Candidate | The patch under test. Main candidate: OpenHands CodeAct 2.1 + Claude 3.5 Sonnet (SWE-bench submission 20241029), from PatchDiff's copy of its `all_preds.jsonl` |
| Hidden tests | SWE-bench's FAIL_TO_PASS / PASS_TO_PASS tests from the PR (`test_patch`). Decide "resolved". **Never used** by DESA, and `benchmark_status` is never used in any rule |
| Drift label | y = 1 drift, 0 aligned. Mostly from Astra (an LLM labeller, 1 run); human overrides in `desa/labels_human.csv` |
| Suite | The tests generated for one instance (`desa_out/loop/<id>/<ts>/suite.json`) |
| T0 | The checked reproduction script, included in the suite as a test with no answer key |
| Answer key | Per test: a list of checks on named observations. Kinds: **must_change** (buggy behaviour must change to X), **must_add** (new behaviour must appear), **must_not_break** (existing behaviour must stay). Each check has `on_fix` (what a correct fix gives) and `on_buggy` |
| Anchor / adversary | The two test writers. Anchor writes the most direct tests; adversary writes tests that reach the same behaviour through a different code path |
| Fault localization | Which functions the issue is about, found by an OrcaLoca-style search agent (gold-free) |
| Focus functions | Functions traced line by line: localization + Stage 2 evidence + the functions gold and candidate change |
| Regression checker | Runs the repo's own existing tests on buggy vs candidate when the candidate edits code outside the localization |

---------------------------------------------------------------------------------------------------------------------

## 3. Data

### 3.1 Instances and labels

| Set | Instances | Labels | Status |
|---|---|---|---|
| Batches 00-10 (development set) | 48 (django, xarray, sphinx); same as Experiments 4 / 4b / 4c (byte-identical batch files) | 23 drift / 25 aligned (Astra, with 6938 overridden to drift by the owner) | Full pipeline + all judges done |
| Batches 11-16 (evaluation set) | 30: 25 django, 3 sphinx, 2 xarray; 19 medium / 11 hard | 14 drift / 16 aligned: Astra and Opus 5.5 agree on 28; sphinx-11510 and 14011 Astra-only (owner kept Astra) | Running (section 9) |

- Batch and label files: `experiment-6/exp_population/batches/batch_00..16.txt`, `labels_batches_00-10.csv`,
  `labels_batches_11-16.csv`. How 11-16 were built (3 versions, archived): `experiment-6/exp_population/README.md`.
- **Batch ordering is not random.** Batches 00-05 hold all 23 drift instances; 06-10 are all aligned. In 11-16, batches
  13 and 14 are all aligned and 16 is all drift. Only full-set numbers are meaningful; never compare per-batch numbers.
- **Batches 11-16: drift ~ unresolved.** 11 of 12 unresolved are drift; 15 of 18 resolved are aligned. "Call every
  unresolved patch drift" scores 26/30 (bal. acc 0.86) with no pipeline. Report this baseline next to every method.
- 11-16 were picked where two LLM labellers agree: clearer cases than the 48, so expect higher scores.
- Earlier use: 16032, 14122, 11740 appear in the preliminary study / `seeds/`; mark them as not fully unseen.

### 3.2 Other agents' patches (not the main candidate)

| Bundle | Contents | Use so far |
|---|---|---|
| `experiment-6/submitted_candidates/` (manifest + `patches/`) | 10 submissions x 73 old Exp 6 instances (730): 7 mini-SWE-agent 2.0.0 configs (Opus 4.5, Sonnet 4.5, Opus 4.6, Gemini 3 Flash, GPT-5.2, Kimi K2.5, MiniMax M2.5) + 3 Benzi DeepSeek runs | Voter check on the 48 (section 7) |
| Upload `sdsl_exp6_batches_11_16_candidate_patches.zip` + manifest | 4 configs x the 30 new instances (120): Qwen3-Coder-30B (OpenHands), Kimi K2.5, GLM-5, Gemini 3.5 Flash (mini-SWE-agent) | Not used yet. All apply; no labels yet |

Quality notes on the 120: resolved 17 / 20 / 22 / 20 of 30 (Qwen / Kimi / GLM / Gemini); gold copies 1 / 2 / 1 / 4;
27 of 30 Qwen patches add scratch scripts at the repo root (removed by the standard cleaning); 3 patches still edit
test files after cleaning (Qwen 2, Kimi 1). To evaluate on them: label each patch first (same labeller settings), then
run Phase 2 onward only (Phase 1 is per instance and shared).

---------------------------------------------------------------------------------------------------------------------

## 4. Pipeline, step by step

All LLM calls go through OpenRouter (`OPENROUTER_API_KEY` from the environment; never printed or stored). Sandboxes
are Modal, built from the SWE-bench images (1 h lifetime). LLM answers are cached under `cache/` (changing a prompt or
`max_tokens` changes the cache key).

One instance, end to end: `bash desa/run_full.sh <id>` (steps marked in `logs/full/<id>.<step>.ok`; a rerun skips
finished steps; `UNTIL=<step>` stops after a step).

| # | Step (module) | Model | Sees | Output |
|---|---|---|---|---|
| 0 | Base checkout (`fault_localization.prepare_base`) | – | – | `work/<id>/base` (git worktree from `cache/repos/`) |
| 1 | Reproducer (`reproduction.cli run`) | DeepSeek V4.1 Flash, reasoning high | issue only | `repro_out/<id>/<ts>/reproduce.py` (last line `BUG_REPRODUCED` / `BUG_NOT_REPRODUCED`), checked by 3 reruns on buggy |
| 1b | Reproduction hints (`reproduction.hints`) | none (tracer + rules + BM25) | issue + the script | `hints.json` (up to 10 functions: exception chain, names in the issue, BM25) |
| 1c | Reproduction gold check (`reproduction.gold_check`) | none | gold (grader-side) | `gold_check.json`: good / still_reproduces_on_gold / breaks_on_gold ... Evaluation only |
| 2 | Fault localization (`fault_localization.cli run --config .../deepseek_off.yaml --hints repro`) | DeepSeek V4.1 Flash, reasoning off | issue + repo + hints | `fault_loc_eval/runs_deepseek_off_hints/<id>/localization.json` |
| 3 | Stage 2 code analysis (`code_analysis.cli run`) | DeepSeek V4.1 Flash, reasoning high, 25 rounds | issue, repo, localization | `outputs/code_analysis/<id>/<ts>/evidence.json` (diagnostic + specification evidence) |
| 4 | Evidence auditor (`code_analysis.auditor`) | config `auditor:` | the finished run | `evidence_audited.json` (adds missed evidence) |
| 5 | Phase 1 loop (`desa.loop`) | anchor GPT 6.2 Sol, adversary Sonnet 5.5, both reasoning high | issue, audited evidence, localization names, T0; never gold, candidate or hidden tests | `desa_out/loop/<id>/<ts>/suite.json` |
| 6 | Gold check of the keys (`desa.key_check`) | none | gold (grader-side) | `gold_check/key_check.json` |
| 7 | Phase 2 traced runs (`desa.phase2`) | none | – | `desa_out/phase2/<id>/<ts>/`: buggy / gold / candidate runs, traces |
| 8 | Regression checker (`desa.regression`) | DeepSeek agent | candidate-patched repo, its own test results | `desa_out/regression/<id>/` |
| 9 | Trace reviewer (`desa.reviewer`) | DeepSeek V4.1 Flash, 30 turns | traces, test observations, patch, issue (no keys, no gold) | `desa_out/review/<id>/<ts>/review.json` |
| 10 | Implementation investigator (`desa.level_agents --level implementation`) | DeepSeek analysis -> Sonnet 5.5 judge | see 6.2 | `desa_out/levels/implementation/<id>/<ts>/result.json` |
| – | Evaluation (`desa.evaluate_rules`, `desa/analysis/plot_roc_rules.py`) | none | gold + labels (grader-side) | `desa_out/eval/<ts>/`, ROC/PR figure |

### 4.1 Phase 1: test generation loop (`desa/loop.py`)

- **Anchor** writes direct tests of the issue, each with one answer key. Up to 6 rounds.
- **Adversary** sees the issue, evidence and every suite test with its path ("not these") and writes a test that
  reaches the same behaviour through a different path. Up to 6 tries; ends after 3 surface variants in a row.
- **Validator (step A, buggy only, 3 runs per test):** drops broken / flaky tests and checks that do not hold on buggy
  as stated (must_change needs on_fix false and on_buggy true on buggy; must_add needs on_fix false; must_not_break
  needs on_fix true). T0 is judged on normalised stdout + exit code (this drops T0 when a script prints changing
  values, e.g. timestamps or tmp paths: happened on 4 of the 48).
- **Path check:** a test's path signature = repo functions called + lines run in focus functions + call sites into
  focus functions. An adversary test is kept only if it adds a new path: at least 1 new call site into a focus
  function or at least 3 new focus lines (stricter rule decided after batch 1). Known limit: cannot see the same
  lines run more often.
- **Stop rule:** at least 2 tests with a valid must_change check, 1 with a valid must_not_break check, 2 kept
  adversary tests; or the round limits. Below the minimum: kept and marked "below minimum".
- Both writer prompts add only "Think like a software developer." Cost on the 48: mean $0.36, max $0.61; 5-8 min.

### 4.2 Gold check of the keys (`desa/key_check.py`)

Runs the suite on gold (3 runs). Every `on_fix` should hold on gold. On the 48 most do; where they do not, the issue and
gold often disagree (e.g. 10999, sphinx-10614). **Intent is defined from the issue + existing behaviour, not from gold**
(definitions.md). Whether to keep keys that fail on gold is an open question (section 10).

### 4.3 Phase 2: traced runs (`desa/phase2.py`, `runner.py`, tracer `code_analysis/sandbox_tools/tracer.py`)

- Fresh sandbox per version; `git apply` (fallback `patch --batch --fuzz=5 -p1 --no-backup-if-mismatch`, as the
  SWE-bench harness). New files at the repo root are removed from candidate patches (agent scratch scripts).
- Focus = loop focus + functions gold or candidate change (same list on all three versions).
- Tracer: function mode everywhere (calls, returns, arguments, exceptions, in-place changes); inside focus functions
  also line-by-line path + locals, object snapshots (stored fields, cap 20) and data-flow links.
- 2 traced runs per test and version (noise baseline: values that differ between the two runs are ignored) + 1 plain run
  (observations for the keys). Patched line numbers are mapped back to buggy numbering.

### 4.4 Regression checker (`desa/regression.py`)

- **Trigger:** the candidate changes at least 2 functions outside the fault localization (owner; was 1). 9 of the 48
  trigger. Untriggered = "no regression" in the rules.
- Code picks existing repo test modules (named after the changed function's source file, then modules mentioning the
  function; `tests/gis_tests/` excluded), runs them on buggy and candidate (candidate's own test-file edits left out);
  pass -> fail confirmed by a rerun.
- Then a DeepSeek agent (Stage 2 tools, 20 rounds) reads the results and decides `regression_found` yes / no.
- `--force` runs untriggered instances into `desa_out/regression_forced/` (not read by any rule).
- It only looks at code outside the localization by design: the 3 drift instances Rule 1 misses (11820, 12663, 6938)
  change nothing outside it, so it cannot catch them.

---------------------------------------------------------------------------------------------------------------------

## 5. Deterministic rules (code only)

All computed by `desa/evaluate_rules.py` from Phase 2 outputs. T0 failures and tests that crash outside `case()` are
listed separately and never count.

| Rule | Drift if | Needs gold | Notes |
|---|---|---|---|
| A | the candidate fails any answer-key check | no | |
| A' | the candidate fails a check in a test that gold passes | yes | Added after seeing results (post hoc) |
| B | A, or any focus-function return value differs from gold (noise removed) | yes | Too many false flags |
| C | B, but trace differences ignored where gold fails a key | yes | |
| A2 | A, or the regression checker found a regression | no | |
| A'+A2 | A', or the regression checker found a regression | yes | |

**Decided (owner, 2026-12-13):**

| Name | Rule | Used when |
|---|---|---|
| **Rule 0** | A2 | no gold patch available (deployment setting) |
| **Rule 1** | A'+A2 | gold available (evaluation setting) |
| **Rule 2** | A'': the candidate fails a test that at least half of other agents' patches pass | on hold, not built. Evidence against it in section 7 |

A fully deterministic Rule 0 (regression part = at least one confirmed pass -> fail repo test, no agent) gives the same
41/48.

**Score version for curves only** (reported results stay at the yes / no cut-off): Rule 1 score = share of keyed
tests gold passes that the candidate fails, + 1 if `regression_found` = yes. Score > 0 is exactly Rule 1 (checked on
all 48). Columns `score_rule1`, `rule1_tests` in `per_instance.csv`.

---------------------------------------------------------------------------------------------------------------------

## 6. LLM judges (gold-free; never see answer keys or key verdicts)

Deterministic and LLM judgements are kept apart: no LLM judge sees the rules' results or the keys (owner).
All answer **misaligned: yes / no** only. DeepSeek sometimes spends every output token on reasoning
(finish_reason=length); every call uses an effort fallback: reasoning high, high, medium, low.

### 6.1 Trace reviewer (`desa/reviewer.py`, prompt `desa/prompts/reviewer.md`, desa-reviewer-v3)

DeepSeek V4.1 Flash, max_tokens 64000, 30 turns. Sees: issue, candidate patch, each test's title, category, printed
observations and exit codes on buggy and candidate, the traces (gold-free focus: suite focus + candidate's changed
functions), call graph, definitions. Can ask an investigator agent (DeepSeek, Stage 2 tools, on the candidate-patched
repo) for evidence. Also states a confidence c; trace score for curves = c if yes, 1 - c if no (self-reported,
not calibrated).

### 6.2 Implementation investigator (`desa/level_agents.py --level implementation`)

Two steps: (1) patch analysis agent (DeepSeek, `prompts/patch_analysis.md`) sees the patch and the buggy sources only,
no issue, and describes what the patch does, with evidence, no verdict; (2) one Sonnet 5.5 call
(`prompts/implementation.md`, v3) sees issue, Stage 2 issue analysis, patch, buggy sources and the analysis, and says
yes / no. Sonnet rejects a forced `tool_choice` when reasoning is on, so it is not forced. `--judge-only` reruns step 2.

### 6.3 LLM label and the retired scope investigator

- **LLM label = drift if the trace reviewer OR the implementation investigator says yes** (owner).
- Owner's framing: drift at 3 levels, implementation / scope / execution; drift if any level flags it. Implementation
  = 6.2, execution = 6.1, scope = the regression checker (part of Rules 0 / 1).
- The **scope investigator** (LLM, `--level scope`, `prompts/scope.md` v3) is **retired**: 5 false flags on the 48.
  GLM 5.3 was tried for it (3/6 on the pilot, too lenient) and reverted. Its saved verdicts stay only in
  `per_instance.csv` (`agent_scope`).

---------------------------------------------------------------------------------------------------------------------

## 7. Results on the 48 (development set; NOT blind)

Labels: 23 drift / 25 aligned. Every rule, cut-off and judge setting was chosen with these 48 in view.

| Method | TP | FP | FN | TN | Correct | Bal. acc | Needs gold |
|---|---|---|---|---|---|---|---|
| Rule A | 19 | 4 | 4 | 21 | 40/48 | 0.83 | no |
| **Rule 0** (A2) | 20 | 4 | 3 | 21 | 41/48 | 0.85 | no |
| A' | 19 | 1 | 4 | 24 | 43/48 | 0.89 | yes |
| **Rule 1** (A'+A2) | 20 | 1 | 3 | 24 | 44/48 | 0.91 | yes |
| Rule B | 22 | 12 | 1 | 13 | 35/48 | 0.74 | yes |
| Rule C | 22 | 9 | 1 | 16 | 38/48 | 0.80 | yes |
| Trace reviewer | 22 | 0 | 1 | 25 | 47/48 | 0.98 | no |
| Implementation investigator | 21 | 1 | 2 | 24 | 45/48 | 0.94 | no |
| **LLM label** (trace OR implementation) | 22 | 1 | 1 | 24 | 46/48 | 0.96 | no |
| Scope investigator (retired) | 23 | 5 | 0 | 20 | 43/48 | 0.90 | no |
| Exp 4b (DeepSeek grader, best earlier method) | 23 | 2 | 0 | 23 | 46/48 | 0.96 | no |

Errors:
- Rule 0 false flags: 10914, 13821, 14559, 14752; misses: 11820, 12663, xarray-6938.
- Rule 1 false flag: 14559; misses: 11820, 12663, xarray-6938 (all change nothing outside the localization; the drift
  is inside the functions that were meant to change).
- Trace reviewer miss: 11728. Implementation: false flag 14559, misses 11728, 11820. LLM label: FP 14559, FN 11728.
- The rules and the LLM judges miss different instances (Rule 1 OR LLM would be 47/48), but the owner chose to report
  them separately; a combined label is not used.

Curves (`desa_out/eval/figures/roc_pr_rules_vs_4b.png`): AUROC / AP: Exp 4b 0.94 / 0.87, Rule 1 score 0.93 / 0.93,
trace confidence 0.996 / 0.995. Rule 0, implementation and the LLM label are yes / no, so they are points, not curves.
The trace number rests on self-reported confidence, 48 instances and post hoc choices.

Regression checker on the 48: triggered on 9; yes on 7 (all drift), no on 11333 (aligned, correct) and 15973 (drift,
missed).

### 7.1 Voter check (validation step B: other agents' patches as a check on the keys; report only)

`desa/voter_check.py`, config `voter_check:`. 9 voters (the 10 submissions minus Benzi October run 2, same model and
agent as run 1); empty patch = abstain; patches with the same lines as our candidate not run; gold copies run but
tagged, main numbers without them; `benchmark_status` never used; 2 plain runs per test; no rate with < 5 voters.

380 runs, 0 errors; 1070 checks, 849 rated. Gold passes and all voters pass: 739; >= half pass: 45.
- `voters_fail_gold_passes` (9 checks, 10554 and 15973, both drift): most voters reproduce the bug itself, i.e. they
  share the drift. The keys are fine. This is why Rule 2 is risky: it would discount real failures.
- `voters_pass_gold_fails` (42 checks, 10 instances): voters do what the key (issue) asks and gold does not
  (e.g. sphinx-7748 gold gives one overload signature, voters both; 11477 gold returns `/nl/optional/None`).
  Supports "intent comes from the issue, not gold". No key was changed.
- On these 48, Sonnet 4.5 patches trip A' on 6, Opus 4.6 on 0, our candidate on 20 (no labels for those patches, so
  no accuracy).

### 7.2 Tested and not adopted

| Idea | Result |
|---|---|
| Fault-localization mismatch as a rule | "Misses the localized spot": same rate in drift and aligned. "Changes code outside": AUROC 0.71, but the number of changed functions alone gives 0.73. Kept only as the regression trigger |
| Breadth from suite traces | AUROC 0.62-0.65; information only |
| Ignore contract-only key failures | Post hoc observation, not a rule |
| Scope investigator | Retired (section 6.3) |
| Combined final label | Computed once; owner chose separate reporting |

---------------------------------------------------------------------------------------------------------------------

## 8. Rules about leakage and honesty (keep these)

- Gold patches and SWE-bench test patches are never shown to any agent. Gold is used only grader-side: key gold
  check, reproduction gold check, rules A' / B / C, gold-copy tags, evaluation.
- `benchmark_status` (resolved) is never an input to any rule or check; it is context only.
- Deterministic and LLM judgements stay separate: no key verdicts or rule outputs go to an LLM judge.
- Choose cut-offs, scores and settings before looking at results; anything chosen afterwards is labelled post hoc.
  On the 48 almost everything is post hoc; batches 11-16 are the first blind test: run once, no tuning afterwards.
- If any answer key is ever changed (e.g. because of the voter check), rerun every rule and the LLM label and label the
  results "revised keys".

---------------------------------------------------------------------------------------------------------------------

## 9. Current state (2026-12-13, evening)

Evaluation run on batches 11-16 with the main candidate (OpenHands + Claude 3.5 Sonnet):
- Steps 0-2 (base checkout, reproduction, hints, reproduction gold check, fault localization) were running at the time
  of writing: 29/30 reproduced (with hints and gold check), 29/30 localized, 0 failed. Check `logs/full/` for the final
  state. `logs/full/freeze.txt` (config / prompt hashes) has NOT been written yet: write it before step 3, e.g.
  `shasum -a 256 desa/config/default.yaml code_analysis/config/default.yaml fault_localization/config/deepseek_off.yaml
  reproduction/config/default.yaml desa/prompts/*.md code_analysis/prompts/*.md > logs/full/freeze.txt`.
- Next: the rest of the chain (`bash desa/run_full.sh <id>` without `UNTIL`, 4 in parallel), then
  `python -m desa.evaluate_rules --batches 11-16`. Report Rule 0, Rule 1, trace reviewer, implementation, LLM label,
  and the "unresolved = drift" baseline. Expected cost ~$15-20 (Phase 1 loop dominates), ~5 h.

Incidents in this run (fixed):
- `work/<id>/base` missing -> added step 0 (`prepare_base`).
- Reproduction hints and the reproduction gold check were missing from the first version of `run_full.sh` -> added as
  1b / 1c; fault localization rerun with hints for all 30.
- OpenRouter workspace budget ($50 / month) ran out mid-run (403); then a shell without the key gave 401. The
  reproducer and the localizer exit 0 on LLM errors, so `run_full.sh` now checks for `llm_error` / 0-call
  `step_failed` and fails the step.

---------------------------------------------------------------------------------------------------------------------

## 10. Open questions and next steps

| Item | Status |
|---|---|
| Batches 11-16 results | Running; first blind test |
| Keys that fail on gold where the issue and gold disagree | Open: (A) keep and mark the cause, (B) drop (= leakage), (C) separate group. Voter check leans A |
| 13821: is a docs line part of the intent? | Open (Rule 0 false flag on a docs key) |
| Rule 2 (A'') | On hold; voter check shows shared drift (10554, 15973) |
| Other agents' patches for 11-16 (120) | Need labels before any run; then Phase 2 onward only |
| Implementation investigator as a score | Would need a new prompt version (confidence); left as a point |
| Fault-localization trigger for the regression checker | Fixed at >= 2 outside; option: run tests-only on all as information |
| Repo balance | Mostly django |
| Paper draft (Overleaf `SDSL_paper_draft_v0`) | Methods section not updated with the final grading |

---------------------------------------------------------------------------------------------------------------------

## 11. File map

| Path | What |
|---|---|
| `desa/run_full.sh` | Whole chain for one instance (steps 0-10, markers in `logs/full/`) |
| `desa/loop.py`, `keys.py`, `validity.py`, `generate.py` | Phase 1 (test generation, answer keys, validation) |
| `desa/key_check.py` | Gold check of the keys (grader-side) |
| `desa/phase2.py`, `runner.py`, `patches.py`, `trace_view.py`, `show_trace.py` | Phase 2 runs, patch application, line maps, trace views |
| `desa/regression.py` | Regression checker |
| `desa/reviewer.py`, `investigator.py` | Trace reviewer + its investigator agent, effort fallback |
| `desa/level_agents.py` | Implementation investigator (and the retired scope investigator) |
| `desa/evaluate_rules.py` | Rules A..A'+A2, LLM label, scores; writes `desa_out/eval/<ts>/rules.json`, `per_instance.csv` |
| `desa/voter_check.py` | Voter check (validation step B) |
| `desa/analysis/plot_roc_rules.py` | ROC / PR figure |
| `desa/prompts/` | anchor, adversary, generate_tests, reviewer (v3), investigator, patch_analysis, implementation (v3), scope (v3, retired), regression |
| `desa/config/default.yaml` | All DESA settings and paths (batches, labels, candidate patch folders, models) |
| `desa/labels_human.csv` | Human label overrides (6938 -> drift) |
| `desa/tests/` | Local tests (no sandbox / LLM): `python -m pytest -q desa/tests` (38 pass) |
| `reproduction/`, `fault_localization/`, `code_analysis/` | Upstream steps (each with its own README and config) |
| `desa/README.md` | Build log with per-module detail and dated decisions |

---------------------------------------------------------------------------------------------------------------------

## 12. Practical notes

- Run from the SDSL root with the venv on (Python 3.12) and `OPENROUTER_API_KEY` set in that same shell
  (e.g. `export OPENROUTER_API_KEY="$(security find-generic-password -s openrouter-2 -w)"`). Check with
  `echo ${#OPENROUTER_API_KEY}` (prints the length only).
- Long runs: start in the background with `nohup caffeinate -i ...`, watch progress in a loop; Ctrl-C stops only the
  watcher. Stop a job with `pkill -f "desa/run_full.sh"` (and the module name).
- zsh: a glob that matches nothing is an error; count marker files with `find logs/full -name '*.<step>.ok' | wc -l`.
- Watch the OpenRouter workspace budget: when exhausted every call returns 403.
- Modal: sandboxes live at most 1 h; earlier parallel runs hit 429 rate limits (clients retry with back-off).
- Do not edit `run_full.sh` while copies of it are running (bash reads scripts as it goes).
