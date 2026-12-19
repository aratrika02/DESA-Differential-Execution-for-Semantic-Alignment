# Ablation of the Phase 1 test-generation block: plan (written before any ablation number was computed)

Date: 2026-12-18. Data: the saved final evaluations, no reruns, no LLM calls:
- 48 development instances: desa_out/eval/20261213-215348/rules.json (not blind)
- 30 evaluation instances:  desa_out/eval/20261214-010713/rules.json (blind for the main results; this ablation is new analysis)
Labels, gold checks, regression results and LLM verdicts are read from those files unchanged.

## Variants (each removes tests from the saved suite, then recomputes the rules on what remains)
| Variant | Tests kept |
|---|---|
| Full | all (reproduces the reported numbers; sanity check) |
| V2 anchor only | role != adversary |
| V8a anchor, round 1 only | role != adversary and (role != anchor or round == 1) |
| V2-ctrl size-matched control | all adversary tests kept; the same number of anchor tests dropped at random per instance; 1000 draws, mean and 5-95% range |
| V0 no tests | none: Rule 0 = Rule 1 = regression checker found a regression |
T0 never counts in any rule (unchanged).

## Reported per variant
Rule 0 (A2) and Rule 1 (A'+A2): TP FP FN TN, balanced accuracy; and instances that flip vs Full (right->wrong, wrong->right).
Also listed unchanged for reference: implementation judge, LLM label, "unresolved = drift" baseline (30 only).
The trace reviewer saw the whole suite; it cannot be ablated without rerunning it (not in this round).

## Known limits
- Filtering a saved suite is not the same as a run that never had those tests (stop rule, adversary "not these" list).
  V2 removes the adversary's tests but keeps anchor tests chosen in a loop that included the adversary.
- Anchor round 2 has 2 tests in all 78 instances, so V8a is expected to equal V2.
- n = 48 and 30; differences of 1-2 instances are within noise.

## Write-up framing (owner, 2026-12-18)
- Purpose of the test-generation and validation block: tests grounded in explicit checks (answer keys validated
  on buggy code), so the judgement is more deterministic than an LLM reading the patch.
- Purpose of the anchor / adversary split: a varied set of distinct tests (the adversary must reach the issue's
  behaviour through a new code path, enforced by the path check).
- Added 2026-12-18 (owner): LLMs tend to generate their preferred interpretation of an issue's intent; the anchor /
  adversary setup was used to get a varied crop of distinct hypotheses (turned into distinct tests).
- Added 2026-12-18 (owner): the system is meant to be grounded in checks, not to trust LLM outputs blindly.
- Report against this: V2 shows the adversary's extra tests did not change Rule 0 / Rule 1 on the 48 and removed one
  false flag on the 30. State it plainly: the tests were distinct by path, but that variety did not add detection
  for the rules.

## Trace reviewer ablation (decided 2026-12-18, before any run)
- Free check done first: the reviewer's verdict cited adversary tests on 42/48 and 27/30, but cited ONLY adversary
  tests on 0/48 and 1/30 (11138, drift, correct). R-anchor would change at most ~1 verdict: not run.
- Run only R-none: same reviewer (DeepSeek, desa-reviewer-v3-notests), same investigator (it can still read code and
  run Python), but no test suite, no traces, no call graph; tools: source, investigate, verdict. 30 evaluation
  instances only. No rerun of R-full (cost/time), so no direct noise estimate.
- Compare against the saved R-full verdicts (eval 20261214-010713): R-full 13 TP / 3 FP / 1 FN / 13 TN, bal. acc 0.87.
- Decision rule fixed now: a difference counts as real only if 3 or more of the 30 verdicts move in the same
  direction (net right->wrong or wrong->right >= 3). Smaller differences are reported as "no measurable difference".
- Also report how many R-none investigations ran code (vs only read code), since the investigator can still execute.

## V-single: the whole block replaced by one LLM call (decided 2026-12-18, before any run)
- Generation: ONE call, original one-shot prompt (prompts/generate_tests.md, desa-generate-tests-v1, unchanged), the
  anchor's model and settings (GPT 6.2 Sol, reasoning high), 6-10 tests with answer keys. Input: the issue, the
  audited Stage 2 evidence (same Stage 2 run as the loop used) and T0 as a set-up example. No adversary, no rounds,
  no path check, no stop rule, no run on buggy before Phase 2. Only the key format is checked (as in the loop).
- Execution: each test once, untraced, on buggy, gold and candidate (fresh sandbox per version).
  Output: desa_out/ablation_single/<id>/ (read by no rule). Code: desa/ablation_single.py, run_single.sh.
- Scoring (desa/analysis/ablation_single_score.py), same rule definitions as evaluate_rules:
  S     = all generated checks;  S+val = the loop's validator rules applied to the one buggy run.
  Report Rule 0 / Rule 1 for S and S+val next to Full, on the 48 and the 30, plus how many tests / checks the
  validator would drop. Sanity check passed before any run: the scorer reproduces the saved Rule 0 / Rule 1 exactly
  when given the full pipeline's suites and runs.
- Decision rule as above: >= 3 net verdict changes on a set counts as a difference.
- Known differences from Full besides the block: the one-shot prompt wording differs from anchor.md; S+val uses 1
  buggy run (Full: 3), so flaky tests are not removed.

## Balanced sample of the 48 (owner, 2026-12-18)
- desa/analysis/sample30_dev.txt: 15 drift + 15 aligned drawn from the 48 (final labels, 6938 = drift),
  random.Random(SEED).sample, drift and aligned drawn separately. Reported as its own set ("dev-sample30").
- First draw (seed 20261218) contained none of Rule 1's 3 misses, so Full had almost no room to be beaten there.
  Owner chose ONE redraw with a new seed fixed in advance (20261219), accepted whatever it gives; no further
  redraws. The free ablations (V2 / V8a / V0) had already been computed on the first draw; no paid ablation was run
  on it. First draw kept for the record in _to_delete/sample30_dev_seed20261218.txt.
- Launch on it: bash desa/analysis/run_rnone.sh desa/analysis/sample30_dev.txt  (same for run_single.sh)
- Generation route (owner, 2026-12-18, for cost): the V-single call goes through OpenRouter's Batch API
  (desa/ablation_single_batch.py: submit / status / collect). Same prompt, model slug and request parameters as the
  normal path (OpenRouterClient.request_params); batch pricing; OpenRouter picks the cheapest batch provider, so
  the serving provider may differ from the anchor's sync calls (recorded per suite in llm_totals).

## Results on dev-sample30 (seed 20261219), 2026-12-18
| Method | Rule 0 | Rule 1 |
|---|---|---|
| Full | 0.800 | 0.867 |
| V2 / V8a (no adversary / anchor round 1) | 0.800 | 0.867 |
| V-single S (one call, no validation) | 0.800 | 0.867 |
| V-single S+val | 0.800 | 0.867 |
| V0 (no tests) | 0.733 | 0.733 |
- V-single differs from Full on 2 instances, both aligned, Rule 0 only: 14752 (Full false flag, S correct) and
  xarray-4075 (S false flag, Full correct). Rule 1 identical on all 30. Validator on the single-call suites would
  drop 1/270 tests and 2/639 checks. 267 tests, 0 generation errors. Batch generation cost $1.69 (30 calls).
- Trace reviewer: R-full (saved) 15/0/0/15, bal 1.00; R-none 14/1/1/14, bal 0.933. Flips: 14787 (aligned,
  right->wrong), 15973 (drift, right->wrong). Net 2 < 3: "no measurable difference" by the pre-set rule.
  R-none investigator ran code heavily (run_python 669 calls, write_script 417 over 30 instances; 5.4 requests per
  instance): R-none removes DESA's prepared tests/traces, not execution. Cost $1.73.
- CORRECTION (same day, after comparing with R-full): the investigator ran code just as much WITH traces.
  Same 30 instances, per instance, R-full -> R-none (sign test over instances that changed):
  investigation requests 3.9 -> 5.4 (22 up / 6 down, p = 0.004); run_python + trace_execution 20.5 -> 22.4
  (18 / 12, p = 0.36); write_script 12.9 -> 13.9 (16 / 12, p = 0.57); reviewer turns 8.4 -> 6.0 (5 / 19, p = 0.007);
  reviewer trace-tool calls 7.0 -> 0. Investigator ran code on 29/30 (R-full) and 30/30 (R-none).
  So: without traces the reviewer asks the investigator more often, but the amount of code run barely changes, and
  R-full's verdicts also rest partly on the investigator's own runs, not only on DESA's traces.
  Counts: desa_out/eval/ablation_rnone_investigator_counts.json

## R-noexec (decided 2026-12-18, before any run)
- Same as R-none (no suite, traces or call graph for the reviewer), and the investigator has no runtime tools
  (list_scripts, write_script, run_python, trace_execution removed; a call by name is refused and counted in
  review.json blocked_runtime_calls). It keeps search, source, Benzi static call graph / data flow and evidence
  tools. Prompts: reviewer_noexec.md, investigator_noexec.md (v1 minus the lines about running code).
- Set: dev-sample30 (seed 20261219). Compare with R-full (1.00) and R-none (0.933) on the same 30.
- Decision rule: >= 3 net verdict changes vs R-full counts as a difference.
- Reading: R-full vs R-noexec = value of all execution (DESA traces + the agent's own runs) to the LLM judge;
  R-none vs R-noexec = value of the agent's own runs when DESA traces are absent.
- V-single through the deterministic pipeline (2026-12-18): traced Phase 2 on the one-call suites
  (desa_out/ablation_single_phase2), gold check of their keys from that gold run (1 run; Full used 3;
  desa/analysis/single_gold_check.py), then evaluate_rules --config desa/config/ablation_single.yaml
  -> desa_out/eval_ablation_single/20261218-154528. Same 30 (dev-sample30), bal. acc, Full vs V-single:
  A 0.767 / 0.767, A' 0.833 / 0.800, B 0.700 / 0.767, C 0.767 / 0.833, Rule 0 0.800 / 0.800, Rule 1 0.867 / 0.867.

## Filed for later: R-execonly (owner, 2026-12-18; not built)
- Trace reviewer that sees the issue, the tests with their outputs and the traces, but not the patch, and has no
  tool to read the candidate's source; helper off. Trace lines that show patched code (`+<n>` lines) STAY as they are
  (owner's choice). With R-noexec (code only) and R-full (both) it gives code-only / execution-only / both with one
  judge on the same instances.

## Results added 2026-12-18 afternoon
- V-noval (validation switched off, original keys put back, saved runs rescored; ablation_novalidation.py):
  Rule 0 dev48 0.855 -> 0.797 (4 aligned newly flagged, 1 drift newly caught), eval30 0.808 -> 0.777 (1 aligned),
  dev-sample30 0.800 -> 0.733; Rule 1 unchanged on all sets. Validation matters without gold; redundant with gold.
- Reviewer arms on dev-sample30 (TP/FP/FN/TN, bal): R-full 15/0/0/15 1.00; R-single 15/1/0/14 0.967 (15973 rerun
  after an output-token-limit failure: verdict drift, correct); R-none 14/1/1/14 0.933; R-noexec 14/1/1/14 0.933
  (helper 6.2 requests/instance, 0 code runs, 0 blocked calls, $3.56). All below the 3-verdict threshold.
