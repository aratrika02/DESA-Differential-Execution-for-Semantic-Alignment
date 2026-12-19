# DESA: Differential Execution and State Analyzer (grader-side)

Runs the same inputs on buggy / gold / candidate under a tracer and compares paths and states.
Grader-side only: uses gold, candidate and hidden tests; nothing here goes to Stage 1, Stage 2 or the
auditor. Plan (2026-12-11): 1 tracer check -> 2 three-version runner -> 3 inputs with answer keys ->
4 validity on buggy -> 5 align/compare -> 6 three-way labels -> 7 verdicts -> 8 report -> 9 test evaluation
(Check A: verdicts on many SWE-bench patches vs F2P labels; Check B: coverage / assertions vs F2P, P2P).

## Step 1: tracer check (`tracer_check.py`)
Our tracer (`code_analysis/sandbox_tools/tracer.py`) vs ExplainBench's py-tracer (`third_party/py-tracer`,
MIT, commit 5ebcbea, tracer/ package only) on Exp 3 reproduction scripts, UNPATCHED repo only.
Per script, fresh processes (same cwd /tmp/repro, PYTHONHASHSEED=0, repo first on PYTHONPATH):
plain, plain_repeat (noise), ours (function mode), pytracer_focus (py-tracer limited to the Stage 1 hint
functions + their direct callers, taken from OUR trace of the same script: patch-blind, and how ExplainBench
uses it), pytracer_full (everything, line level, capped by --timeout). Defaults: 1 script, 300 s per run.
`sandbox_tools/sitecustomize.py` counts Django SQL executions and QuerySet evaluations in every run.
py-tracer needs jsonpickle: 4.1.1 on Python >= 3.8, 3.4.2 on 3.7, 2.2.0 on 3.6 (wheels in cache/desa/wheels;
uploaded as files; sandboxes have no network).

Local dry run (Django 3.2, Python 3.10, 2026-12-11): py-tracer added 1 SQL query and 1 QuerySet evaluation
to a script that never evaluates its QuerySet (plain 186 / 11, ours 186 / 11, py-tracer 187 / 12): its
safe_copy pickles every recorded value, and pickling a QuerySet runs it. Focused mode on the same script:
2.3 s / 5 KB (full: 22 s / 115 MB), but the same +1 query, because the QuerySet is an argument of the
focused function.

    python -m desa.tracer_check --ids django__django-14434 ...      # -> desa_out/tracer_check/

## Steps 2-4 (built 2026-12-11; our tracer only)
- `generate.py` (step 3a+b): suite per instance in `desa_out/inputs/<id>/`: the cited Exp 3 reproduction
  scripts (no key) + LLM-generated tests (`prompts/generate_tests.md`, desa-generate-tests-v1; model under
  `generator:` in `config/default.yaml`) from Stage 2 `evidence_audited.json` (else `evidence.json`), with the
  reproduction scripts as set-up examples. Never sees gold, candidate or SWE-bench tests.
  Each test prints its observations through `sandbox_tools/desa_obs.py` (`case()` / `observe()`; plain JSON,
  no repr of arbitrary objects); its answer key (`keys.py`) is a list of checks on named observations:
  kind must_change / must_not_break / must_add, on_fix, on_buggy, plus category, level, basis, evidence ids,
  allowed_variation, unspecified. Malformed keys are rejected at generation.
- `validity.py` (step 4): buggy only, 3 runs per input. Dropped: broken (timeout, non-zero exit = crash
  outside case(), no observations), flaky (runs differ). Per expectation: must_change needs on_fix FALSE and
  on_buggy TRUE on buggy (fails for the issue's reason); must_add needs on_fix FALSE; must_not_break needs
  on_fix TRUE. Kept tests keep only valid expectations -> `suite_valid.json`.
- `runner.py` (step 2): fresh sandbox per version, `git apply` gold (dataset) or candidate (OpenHands logs,
  minus new root files); same inputs, PYTHONHASHSEED=0, repo first on PYTHONPATH; reproduction scripts back
  in /tmp/repro; `--trace` adds a run under our tracer (gzip traces). -> `desa_out/runs/<id>/<version>.json`
- Not yet: 3c existing repo tests reaching the patched code, 3d Hypothesis; steps 5-8 (align, compare,
  labels, verdicts, report).

    python -m code_analysis.auditor --instance-id ID          # evidence_audited.json (if not done)
    python -m desa.generate --instance-id ID
    python -m desa.validity --instance-id ID
    python -m desa.runner --instance-id ID --versions gold candidate --suite desa_out/inputs/ID/suite_valid.json --trace

## Step 1 result (2026-12-11, dev set + batch 1, 9 instances, 1 script each) -> use OUR tracer
- Ours: same output / exit as plain on all 9; 0 extra SQL, 0 extra QuerySet evaluations; 0.5-7 s; largest
  trace 24 MB (13406); ~45% of recorded values are type-only (the state gap; snapshot option planned).
- py-tracer full: crashes 3 of 6 Django scripts (14434, 13406, 12663) right after `from django.conf import
  settings`: serializing the unconfigured lazy settings object forces settings loading ->
  ImproperlyConfigured. It ran on Python 3.6 with jsonpickle 2.2.0 (10999 completed). On xarray it completed
  and captured more content (527/2354 type-only vs ours 1100/2449) but with many serialization failures
  (RecursionError on DataArray, AttributeError on Frozen / DataArrayCoordinates).
- py-tracer focused: never ran (bug: DESA_ALLOWED placed after `timeout`; fixed, not rerun).
- xarray-6938's reproduction script differs between two plain runs (not deterministic).
- Outcome comparison now includes the exception type (exit code alone hid 12663's different crash).

## Snapshot option (2026-12-12)
Our tracer has `--snapshot` (see code_analysis/README.md): objects by their stored fields, no object code run.
`desa.runner --trace --snapshot [--snapshot-functions f,Class.g]`. The tracer check has an `ours_snapshot`
run (snapshots everywhere, depth 2) and `--only-ours` (skip py-tracer). Same commit fixed a latent side effect
in the default mode: isinstance() on a Django lazy object loads it (it reads __class__).

    python -m desa.tracer_check --only-ours --ids ...

## Phase 1 plan: differential test generation + validation (decisions 2026-12-12, owner)
Two phases: (1) generate and validate differential tests; (2) run them (+ reproduction scripts) under the
tracer on buggy / gold / candidate and compare. Phase 1 first.

| Topic | Decision |
|---|---|
| Flow | Diagram 1: reproduction -> localization -> code analysis agent -> auditor -> test generator -> validator, with a validator -> generator loop. The generator asking the code analysis agent for more evidence (diagram 2) comes later, if tests fail for lack of evidence |
| Auditor | Unchanged (adds evidence the agent missed); the generator reads `evidence_audited.json` |
| Per test (answer key) | Inputs; expected outcome on a correct fix; what must change vs buggy; what must not change (`must_change` / `must_add` / `must_not_break`) |
| Validation, step A (first) | Buggy code only (3 runs: drop broken / flaky tests and checks that do not hold on buggy as stated). All other agents' SWE-bench patches are kept for judging the tests at the end |
| Validation, step B (after A) | Split each instance's other-agent patches in half: one half used in the loop, the other half kept for judging. Candidate (OpenHands CodeAct 2.1) and gold never in the loop |
| Test disagrees with a patch label | Keep the test, record a score (e.g. accepts 9/10 resolved, rejects 4/7 failed); no drop |
| Stop rule | >= 2 tests with a valid must_change check, >= 1 with a valid must_not_break check and >= 2 kept adversary tests (raised from 1 on 2026-12-12), or the round limits |
| Minimum not reached | Keep the instance with its valid tests, marked "below minimum" |
| Dev set | 14434, 6461, 13406, 12663 (all four have a checked reproduction script from the new reproducer, gold check good) |
| Generator (AIR-inspired) | Anchor (LLM): the most direct tests of the issue, one answer key each. Adversary (LLM): sees the issue, the evidence and every suite test with its path as "not these"; writes a test reaching the issue's behaviour through a different path; it re-enters at the validator. Both prompts add only "Think like a software developer." |
| T0 | The checked reproduction script (repro_out) is in the suite, no key |
| Path check | Signature = repo functions called + lines in focus functions + call sites into them; focus = localization + functions enclosing evidence lines + their direct callers in T0's trace. Anchor tests always kept; an adversary test only if it adds a new path, else surface variant. New path (2026-12-12, after batch 1): >= 1 new call site into a focus function OR >= 3 new lines in focus functions; new functions outside the focus set (setup code) do not count |
| Rounds | Anchor up to 6 rounds; then adversary up to 6 tries, ending after 3 surface variants in a row |
| Models | Anchor: openai/gpt-6.2-sol; adversary: anthropic/claude-sonnet-5.5 (both reasoning high, via OpenRouter) |

## Phase 1 loop (`loop.py`, built 2026-12-12)
    python -m desa.loop --instance-id ID       # -> desa_out/loop/<id>/<ts>/ (suite.json, paths.json, log.json, tests/, repro/)
    python -m desa.runner --instance-id ID --suite desa_out/loop/ID/<ts>/suite.json --versions gold candidate --trace
Inputs: issue, Stage 2 `evidence_audited.json`, `repro_out/<id>/latest/reproduce.py` (T0), localization
`fault_loc_eval/runs_deepseek_off_hints/<id>/localization.json` (focus only; not shown to the agents).
Sandbox tools: `focus_functions.py` (ast: localization names + innermost defs overlapping evidence lines; repo test
files left out), `path_sig.py` (signature from a function-mode trace with `--state-functions` = focus).
One fresh sandbox per anchor round / adversary try. Settings under `loop:` in config/default.yaml.

## Gold check of the answer keys (`key_check.py`, grader-side, built 2026-12-12)
The loop checks keys on buggy only. This runs the loop's suite on gold (runner, 3 runs, no trace) and checks every
on_fix: ok / fails_on_gold (must_change, must_add) / breaks_on_gold (must_not_break) / missing; tests: passes_gold,
fails_gold, flaky_on_gold, broken_on_gold; T0 by its marker. Nothing goes back to the agents.
    python -m desa.key_check --instance-id ID     # -> desa_out/loop/<id>/<ts>/gold_check/key_check.json

## Phase 2, step 1: traced runs on buggy / gold / candidate (`phase2.py`, built 2026-12-12)
Decisions (owner, 2026-12-12): focus = loop focus + functions gold and candidate change (both, same list on all
versions); inside focus functions: line-by-line path + locals, snapshots (stored fields) and data-flow links; function
mode (calls, args, returns, exceptions, in-place changes) everywhere; 2 traced runs per test and version (noise
baseline) + 1 plain run; pilot 14434 + xarray-6461.
Patched line numbers are mapped back to buggy numbering (`patches.py`; lines a patch added show as +N).
    python -m desa.phase2 --instance-id ID            # -> desa_out/phase2/<id>/<ts>/
    python -m desa.show_trace --instance-id ID --test T3 [--fn rename_column]   # side-by-side reading
Bug fixed on the way (2026-12-12): reproduction.agent.restore_repo cut the first letter of a path when the first git
status line was a modified tracked file (the executors strip the output). No earlier run had repo changes to undo
(0 of 292 reproducer records; no loop log), so no results change.

## Tier 2: trace reviewer (built 2026-12-12; gold-free)
    python -m desa.reviewer --instance-id ID [--prompt-only]   # -> desa_out/review/<id>/<ts>/review.json
- `trace_view.py`: buggy vs candidate traces as unified-diff hunks (" " same, "-" buggy, "+" candidate, "@@" call
  path); folds (same path AND values) with ids; every differing line shown; source text on lines (buggy numbering,
  +N = candidate patch line); non-focus calls one line each; "Δ field" for deeper differences; noise (differs between
  the two runs of a version) shown as <varies>; focus-only view when the full diff is longer than a page or the path
  is noisy (parallel builds); recurring-difference line per test; call-graph diff; tools expand / events / find /
  source / slice. Focus for tier 2 = suite focus + candidate's changed functions (gold's changed functions left out).
- `investigator.py`: Stage 2 agent (all tools; DeepSeek v4.1 flash) on the base repo with the candidate patch applied,
  unpatched copy at <scratch>/buggy_repo; one agent per review; 15 rounds per request; answers with evidence via
  `report`. Benzi runs on work/<id>/candidate if it matches the sandbox.
- `reviewer.py`: DeepSeek v4.1 flash (2026-12-13; was Sonnet 5.5); no answer keys or key verdicts in its input, only what each test printed and its exit code (prompt desa-reviewer-v3: misaligned yes / no only); first message = definitions (definitions.md without its labelled examples and change
  log), issue, candidate patch, suite (titles and categories), call graph, first page of each test (budget
  200k chars); tools above + investigate (max 30) + verdict (drift / aligned / undetermined, confidence, cited evidence);
  30 turns then a forced verdict (was 60).
Known limits: snapshot field cap (20) can hide whether an object gained fields (13406's Query); slice follows locals
only; the investigator's trace_execution records the patched repo only; sandbox lifetime 1 h.

## Tier-1 rule evaluation (`evaluate_rules.py`, grader-side, uses gold)
Rules A (keys), B (A or a non-noise focus return-value difference vs gold at the same call position),
C (A, or such a difference in an instance where gold passes every test), per instance, vs the Astra labels
(`paths.labels`). T0 failures / crashes outside case() are listed but, as before, not counted in A.

    python -m desa.evaluate_rules --batches 0-5 [--details]     # or --ids ...; default: all phase-2 outputs
    # -> desa_out/eval/<ts>/rules.json, per_instance.csv

Candidate patches: `paths.candidate_logs/<id>/patch.diff`, else `paths.candidate_patches_extra/<id>/patch.diff`
(same OpenHands run, from PatchDiff's all_preds.jsonl; needed for batches 07-10).

## Regression checker (`regression.py`, prompt `prompts/regression.md`, gold-free)
Trigger: >= `regression.min_outside` (2) candidate-changed functions outside the fault localization. Then, in one
sandbox: existing repo test modules that mention those functions (by name; capped) run on buggy and on the
candidate (its test-file changes left out); pass -> fail confirmed by a second run of both; then the Stage 2 agent
(DeepSeek, 20 rounds) checks callers / downstream behaviour and judges each pass -> fail; `regression_report`
gives findings + regression_found yes / no / unclear. Rule A2 in `evaluate_rules.py` = A or regression_found == yes.

    python -m desa.regression --batches 0-10 --list            # which instances trigger (9 of 48)
    python -m desa.regression --instance-id ID [--tests-only]  # -> desa_out/regression/<id>/<ts>/regression.json

## Level investigators (`level_agents.py`, prompts `implementation.md` / `scope.md`, gold-free, no keys)
Owner's 3-level design (2026-12-13): implementation / scope / trace (= `reviewer.py`), each an LLM judge with
misaligned yes / no (no third option), kept apart from the deterministic rules. Both run the Stage 2 agent (DeepSeek, all
tools, 20 rounds; config `levels:`) on the candidate-patched repo + an unpatched copy.
- implementation, two steps (owner, 2026-12-13): (1) patch analysis agent (Stage 2 agent, prompt `patch_analysis.md`)
  sees only the patch + the buggy source of each changed function (no issue, no reproduction script), describes each
  behaviour change with runs, no verdict -> `patch_report` (analysis.json); (2) judge (Sonnet 5.5, config `levels.judge`), one LLM call, no tools: issue,
  Stage 2 issue analysis, patch, buggy sources, the patch analysis -> rules "when X, now Y (before: Z)" with their
  relation to the issue + misaligned yes / no -> `implementation_report`.
- scope: issue, Stage 2 issue analysis + suite focus functions, fault localization, candidate patch + changed
  functions, regression checker results ("not run" if it did not trigger) -> too_narrow / too_broad findings -> `scope_report`.

    python -m desa.level_agents --level implementation --instance-id ID [--prompt-only]
    python -m desa.level_agents --level scope --batches 0-10      # -> desa_out/levels/<level>/<id>/<ts>/result.json
`evaluate_rules.py` lists the three LLM verdicts (trace, scope_agent, implementation) separately from rules A-C / A2.

## Decided drift rules (owner, 2026-12-13)
| Name | Rule | When |
|---|---|---|
| Rule 0 | A2 = any answer-key check fails, or the regression checker finds a regression | no gold patch available |
| Rule 1 | A'+A2 = a keyed test fails that gold passes, or the regression checker finds a regression | gold patch available (evaluation) |
| Rule 2 | A'' = a keyed test fails that >= half of ~10 other agents' patches pass | on hold, to be tested |

## Voter check: other agents' patches as a check on the answer keys (validation step B; owner, 2026-12-13)

`desa/voter_check.py`. Grader-side, report only: no test or key is dropped. Settings were fixed before any run (config `voter_check:`).

| Setting | Decision |
|---|---|
| Voters | 9 SWE-bench submissions from `experiment-6/submitted_candidates/` (7 mini-SWE-agent 2.0.0 configs, Benzi August run 2, Benzi October run 1). Benzi October run 2 is left out: same model and agent as run 1 |
| Patches | Original patches, with new files at the repo root removed (same cleaning as the candidate). An empty patch = the voter abstains |
| Same as candidate | A voter patch that changes the same lines as our candidate (whitespace-normalised) is not run. `run_same_as_candidate: true` runs them instead |
| Gold copies | A voter patch that changes the same lines as gold is run and tagged. Rates are reported with and without these patches; the main number is without |
| Not used | `benchmark_status` (resolved / unresolved) |
| Runs | The validated suite, plain runs (no trace), 2 runs per test, same runner as phase 2, judged with `key_check.judge_test` |
| Rate per check | Voters where the check holds / voters with a result. A flaky test, a crashed test or a missing observation gives no result. No rate with fewer than 5 voters |
| Flags | `voters_fail_gold_passes`: gold passes, under half the voters do (the key may be over-specific). `voters_pass_gold_fails`: gold fails, at least half the voters pass (the voters side with the issue) |

```bash
python -m desa.voter_check --prepare        # tags the patches -> desa_out/voter_check/voters.csv
python -m desa.voter_check --list           # "<instance> <voter>" pairs still to run
python -m desa.voter_check --instance-id ID --voter SUB
python -m desa.voter_check --summarize      # checks.csv, tests.csv, summary.json
```

`--prepare` on the 48: 432 voter patches; 380 to run (57 of them gold copies), 4 empty, 48 same as the candidate. 20 of the 48 same-as-candidate patches are on the 3 instances whose candidate is itself a gold copy (10914: 7, 12419: 4, 13109: 9). Fewer than 5 voters without gold copies (no main rate) on 10 instances: 10914, 10999, 13109, 14580, 16139 (same-as-candidate patches); 14089, 14559, 15375, sphinx-10323, sphinx-8475 (gold copies).

## LLM label (owner, 2026-12-13)

LLM label = drift if the trace reviewer (`desa/reviewer.py`) OR the implementation investigator (`desa/level_agents.py --level implementation`) says yes. It is reported apart from Rules 0 / 1. The scope investigator is retired: no new runs; its saved verdicts stay only in `per_instance.csv` (`agent_scope`). Scope is covered by the regression checker (deterministic test runs + a DeepSeek decider), which is already part of Rules 0 / 1. On the 48 (before the trace reruns of 12663 and 14434): TP 22, FP 1 (14559), FN 1 (11728), TN 24, 46/48, bal. acc 0.96.

Reporting (owner, 2026-12-13): the deterministic result (Rule 0 / Rule 1) and the LLM label are reported separately. There is no combined final label.

## Scores for ROC / PR curves (owner, 2026-12-13; curves only, reporting stays at the yes / no cut-offs)

| Method | Score | Cut-off = the reported result |
|---|---|---|
| Rule 1 | share of keyed tests gold passes that the candidate fails, + 1 if `regression_found` = yes (`scores.rule1`, `score_rule1` in per_instance.csv) | score > 0 = A'+A2 (checked on all 48) |
| Trace reviewer | its stated confidence c: yes -> c, no -> 1 - c (`score_trace`); self-reported, not calibrated | score >= 0.5 = its yes / no |
| Rule 0, implementation, LLM label | none (yes / no): plotted as points with balanced accuracy, no AUROC | – |

`desa/analysis/plot_roc_rules.py` -> `desa_out/eval/figures/roc_pr_rules_vs_4b.png`. First run (2026-12-13, 14434 still without a trace verdict, scored 0): AUROC / AP: Exp 4b 0.94 / 0.87; Rule 1 score 0.93 / 0.93; trace confidence 0.997 / 0.997. Score definitions were chosen after the 48 results were known (not blind).

Voter check results (2026-12-13, 380/380 runs, 0 errors): 1070 checks, 849 with a rate (>= 5 voters, gold copies left out). Gold passes and all voters pass: 739; gold passes and >= half pass: 45. Flags: 42 `voters_pass_gold_fails` (sphinx-7748 10, 12209 9, sphinx-10614 6, 11477 5, xarray-4687 3, sphinx-10449 3, xarray-7229 2, 13821 2, sphinx-7985 1, 11749 1) and 9 `voters_fail_gold_passes` (10554 6, 15973 3). On 10554 and 15973 (both drift) most voters reproduce the bug itself (10554: the "ORDER BY term does not match" DatabaseError; 15973: the through table missing), so these flags are shared voter failures, not over-specific keys. Report only; no key changed.

Voter check, details (2026-12-13; recorded only, no result or key changed):

| Gold vs voters (rate without gold copies) | Checks |
|---|---|
| Gold passes, all voters pass | 739 |
| Gold passes, >= half pass | 45 |
| Gold passes, < half pass (`voters_fail_gold_passes`) | 9 |
| Gold fails, >= half pass (`voters_pass_gold_fails`) | 42 |
| Gold fails, < half pass | 12 |
| Gold check had no result | 2 |

`voters_pass_gold_fails` examples (voters behave as the key / issue asks, gold does not):

| Instance (label) | Key expects | Gold gives | Voters pass | Candidate fails it |
|---|---|---|---|---|
| sphinx-7748 (drift) | both overload signatures | only the first | 9/9 | no |
| 12209 (drift) | save does not raise | IntegrityError | 8/8 | no |
| 11477 (aligned) | `/nl/optional/` | `/nl/optional/None` | 8/9 | no |
| sphinx-10449 (aligned) | no "Return type:" for a class | has it | 9/9 | no |
| xarray-7229 (drift) | `{"standard_name": "time"}` | `{}` | 9/9 | no |
| sphinx-10614 (drift) | – | – | 5-8/9 | yes (6 checks) |
| 13821 (aligned) | docs no longer say "SQLite 3.8.3" | still says it | 6/8 | yes (2 checks) |
| xarray-4687, sphinx-7985, 11749 (drift) | – | – | 5-8/9 | yes (3 checks in total) |

Notes:
- Rule 2 (A''): on 10554 and 15973 most voters share the drift, so A'' would discount the candidate's failures on those tests. Evidence against A'' as defined.
- Intent (keys that fail on gold): in 42 of the 54 rated cases most voters side with the key (issue), not gold. Open question not decided.
- Rule 1 ignores tests gold fails; its catches on these drift instances come from other tests, so its result is unchanged. 13821 (aligned) is a Rule 0 false flag on the docs key; whether a docs line is part of the intent is an open owner decision.
