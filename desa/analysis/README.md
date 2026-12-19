# DESA ablations of the test-generation block: results so far

Status: 2026-12-18, 16:30. All runs finished. Full plan, decisions and dated notes:
`ablation_phase1_plan.md` (same folder). Every number below can be recomputed from the files in section 8.

---

## 1. What is being tested

DESA judges a candidate patch by (a) writing executable tests of the issue, each with an answer key, (b) running
them on the buggy code, the gold fix and the candidate under a tracer, and (c) judging the candidate with
deterministic rules and with LLM judges.

This study removes parts of step (a), the **test-generation and validation block**, and checks how detection changes.

**Why the block exists (design intent, owner):**
- **A system grounded in checks, not in trust of LLM outputs.** LLMs write the tests, but nothing they write is
  taken on trust: every test has an answer key (what a correct fix must change, add or keep), the keys are run and
  validated on the buggy code before use, and the verdict comes from executing the candidate against them. This
  makes the judgement **more deterministic** than an LLM reading the patch.
- **Anchor / adversary, against the LLM's preferred reading.** An LLM asked about an issue tends to produce its own
  preferred interpretation of the intent and variations on it. The anchor / adversary split (after AIR) exists to get
  a **varied set of distinct hypotheses about what the issue asks, turned into distinct tests**: the anchor writes the
  direct tests; the adversary must reach the issue's behaviour through a different code path, enforced by a path
  check.

The question is whether each part of that design adds detection.

---

## 2. Data

| Set | Instances | Drift / aligned | Note |
|---|---|---|---|
| dev48 | 48 | 23 / 25 | development set; every pipeline setting was chosen on it (not blind) |
| eval30 | 30 | 14 / 16 | blind evaluation set; drift ≈ "unresolved" there (baseline 0.86) |
| dev-sample30 | 30 drawn from dev48 | 15 / 15 | `sample30_dev.txt`, seed 20261219 (main set for the paid ablations) |

dev-sample30: drift and aligned drawn separately at random. A first draw (seed 20261218) held none of Rule 1's 3
misses, so Full had no room to be beaten; one redraw with a seed fixed in advance was made and accepted as is.
Two draws moved Full's Rule 1 by 0.10, so **differences below ~0.1 on a 30-instance sample are noise**.

Metric: balanced accuracy (mean of the share of drift caught and the share of aligned left alone; 0.5 = chance).
Decision rule fixed before each paid run: a difference counts only if **3 or more verdicts move the same way**.

---

## 3. Variants

| Variant | What is removed or replaced | Cost |
|---|---|---|
| Full | nothing (the pipeline as reported) | – |
| V2 | adversary tests (anchor tests only) | free: filter saved suites |
| V8a | adversary + anchor feedback rounds (anchor round 1 only) | free |
| V2-ctrl | size control for V2: drop as many random anchor tests as there are adversary tests (1000 draws) | free |
| V0 | all generated tests (rules = regression checker only) | free |
| V-single | the whole block replaced by **one LLM call** (GPT 6.2 Sol, same model as the anchor; issue + Stage 2 evidence + T0 as set-up example; original one-shot prompt; no validation, no adversary, no rounds) | Batch API $1.69 for 30 + sandboxes |
| V-single + val | V-single with the validator's rules applied to its one buggy run | free |
| V-noval | Full's tests with their **original** answer keys (validation switched off), scored on the saved runs | free |
| R-none | trace reviewer with no tests, traces or call graph (its helper agent can still read and run code) | $1.73 |
| R-noexec | R-none, and the helper agent cannot run code (read / search / static analysis only) | $3.56 |
| R-single | trace reviewer on the traces of the V-single tests | $1.67 |

---

## 4. Results: deterministic rules

Rule 0 = fails any key, or a regression found (no gold needed). Rule 1 = fails a key in a test gold passes, or a
regression found.

### 4.1 Removing parts of the loop (free variants)

| Variant | dev48 R0 | dev48 R1 | eval30 R0 | eval30 R1 | dev-sample30 R0 | dev-sample30 R1 |
|---|---|---|---|---|---|---|
| Full | 0.855 | 0.915 | 0.808 | 0.835 | 0.800 | 0.867 |
| V2 (no adversary) | 0.855 | 0.915 | 0.839 | 0.866 | 0.800 | 0.867 |
| V8a (anchor round 1) | = V2 | = V2 | = V2 | = V2 | = V2 | = V2 |
| V2-ctrl (size control) | 0.855 | 0.901 | 0.821 | 0.843 | 0.803 | 0.864 |
| V0 (no tests) | 0.652 | 0.652 | 0.612 | 0.612 | 0.733 | 0.733 |

- No drift case in any set was caught only by an adversary test. On eval30 the adversary's one unique effect was
  a false flag (11740).
- The anchor almost never used its feedback rounds: 623 of 625 anchor tests come from round 1.
- Without tests, Rule 0 on eval30 catches 4 of 14 drift cases instead of 13.

### 4.2 One LLM call instead of the whole block (V-single, dev-sample30)

From `evaluate_rules.py` on V-single's own traced runs and gold check:

| Rule | Full | V-single | Instances that differ |
|---|---|---|---|
| A | 0.767 | 0.767 | 14752 (aligned: Full wrong), xarray-4075 (aligned: V-single wrong) |
| A' | 0.833 | 0.800 | sphinx-8120 (drift: Full right) |
| B | 0.700 | 0.767 | 14752, sphinx-8475 (aligned: Full wrong) |
| C | 0.767 | 0.833 | same as B |
| **Rule 0** | **0.800** | **0.800** | swap as in A |
| **Rule 1** | **0.867** | **0.867** | none |

- V-single + val gives the same Rule 0 / Rule 1; validation would drop 1 of 270 tests and 2 of 639 checks.
- 267 tests generated (about 9 per instance vs about 10 in Full), 0 generation errors.
- Gold passes 258 of 297 V-single tests (T0 included).
- Untraced and traced runs of V-single give the same Rule A / A' verdict on all 30.

### 4.3 Validation on the buggy code (V-noval)

The loop's log keeps every answer key as first written. V-noval puts back the checks the validator dropped and
rescores the saved runs (`ablation_novalidation.py`).

| Set | Rule 0 with validation | Rule 0 without | Changes | Rule 1 with / without |
|---|---|---|---|---|
| dev48 | 0.855 | **0.797** | 4 aligned wrongly flagged (11477, xarray-6721, 12419, 14089); 1 drift newly caught (11820) | 0.915 / 0.915 |
| eval30 (blind) | 0.808 | **0.777** | 1 aligned wrongly flagged (14238) | 0.835 / 0.835 |
| dev-sample30 | 0.800 | **0.733** | 3 aligned wrongly flagged; 1 drift newly caught | 0.867 / 0.867 |

- Without gold (deployment setting), validation prevents false alarms: a key that is wrong about the buggy code
  also fails on a correct candidate. dev48: net 3 (meets the threshold); eval30: same direction, 1 instance.
- With gold, validation is redundant: Rule 1 only counts failures in tests gold passes, and a wrong key usually
  fails on gold too.
- How often it acts: 2-5% of checks dropped (dev48 33 / 1,212; eval30 42 / 817), on 9-17 instances per set. Main
  reasons: "must stay the same" checks that already fail on buggy; keys naming an observation the test never
  records; predicted buggy behaviour that did not happen.
- Limit: 7 tests (dev48) the validator dropped whole were never run in Phase 2 and could not be put back; they could
  only add failures, so the real effect of switching validation off is, if anything, larger.
- The one-call (V-single) tests needed almost no validation (1 / 270 tests, 2 / 639 checks): a property of how
  those tests were written, not evidence that validation is unnecessary.

---

## 5. Results: trace reviewer (LLM judge), dev-sample30

| Arm | Reviewer sees | TP | FP | FN | TN | Bal. acc |
|---|---|---|---|---|---|---|
| R-full (saved) | loop's tests, observations, traces, call graph; helper can run code | 15 | 0 | 0 | 15 | 1.00 |
| R-single | one-call tests + their traces; helper can run code | 15 | 1 | 0 | 14 | 0.967 |
| R-none | no tests / traces; helper can run code | 14 | 1 | 1 | 14 | 0.933 |
| R-noexec | no tests / traces; helper can only read and statically analyse code | 14 | 1 | 1 | 14 | 0.933 |
| (Implementation judge, different judge: issue + patch + buggy source) | | 14 | 1 | 1 | 14 | 0.933 |

Verdicts that differ from R-full (all right → wrong): R-single: xarray-4075 (aligned). R-none: 14787 (aligned),
15973 (drift). R-noexec: 14559 (aligned), 15973 (drift). Every arm is below the threshold of 3:
**no measurable difference from R-full in any arm**.

- R-single: the first run of 15973 ended without a verdict (DeepSeek hit its output-token limit on every retry);
  a rerun of that one instance (cached turns replayed, the failed turn retried) gave a verdict (drift, correct).
- xarray-4075 is also V-single's one Rule 0 error: the one-call tests seem to make that aligned patch look like drift.
- R-noexec: the helper never tried to run code (0 blocked calls); it made more requests (6.2 per instance vs 3.9 in
  R-full) and cost more ($3.56 vs $1.49).

**Helper agent's code execution (R-full vs R-none):**
- **The helper agent runs code heavily with or without DESA's traces** (per instance, R-full → R-none; sign test
  over instances that changed):

| Measure | R-full | R-none | up / down | p |
|---|---|---|---|---|
| Reviewer requests to the helper | 3.9 | 5.4 | 22 / 6 | 0.004 |
| Helper code runs (`run_python` + `trace_execution`) | 20.5 | 22.4 | 18 / 12 | 0.36 |
| Helper scripts written | 12.9 | 13.9 | 16 / 12 | 0.57 |
| Reviewer's own trace lookups | 7.0 | 0 | 0 / 26 | – |
| Reviewer turns | 8.4 | 6.0 | 5 / 19 | 0.007 |

  Without traces the reviewer asks its helper more often, but the amount of code run does not change. So R-full's
  verdicts also rest partly on the helper's own runs, not only on DESA's traces. R-none removes DESA's traces, not
  execution.

---

## 6. Two evidence sources: code vs execution

| Evidence | Judge | dev48 | eval30 (blind) | dev-sample30 |
|---|---|---|---|---|
| Code only | Implementation judge (LLM) | 0.937 | 1.000 | 0.933 |
| Code only | Trace reviewer, R-noexec | – | – | 0.933 |
| Execution only: test outcomes | Rule A (code) | 0.833 | 0.732 | 0.767 |
| Execution only: traces | any focus-function value differs from gold (code) | 0.798 | 0.647 | 0.767 |
| Execution + regression tests | Rule 0 / Rule 1 | 0.855 / 0.915 | 0.808 / 0.835 | 0.800 / 0.867 |
| Code + execution | Trace reviewer, R-full | 0.978 | 0.871 | 1.000 |

**Main pair: code-only (implementation judge) vs execution-only (Rule 1), both sets:**

| | dev48 | eval30 |
|---|---|---|
| Same verdict | 45 / 48 | 25 / 30 |
| Correct when they agree | 43 / 45 | 25 / 25 |
| Wrong on both | 2 (11820, 14559) | 0 |

The two sources make mostly different errors; where they agree the verdict is almost always right (usable as a
confidence signal: accept on agreement, send disagreements to a person). Code alone is the stronger single source.
Within one judge (trace reviewer, dev-sample30), code + execution (1.00) vs code only (0.933) is within noise.

Filed for later: R-execonly (trace reviewer without the patch; patched-code trace lines kept), to complete
code-only / execution-only / both with one judge.

---

## 7. Narrative (what the results support so far)

**Supported**
- **Executable tests with answer keys are what makes the deterministic rules work.** Without them the rules fall
  from 0.80–0.92 to 0.61–0.73.
- **The generation loop's extra stages add no measurable detection.** The adversary (and its path check), the
  anchor's feedback rounds and the validator change nothing measurable; one LLM call gives the same Rule 0 / Rule 1.
- Frame it against the design intent: the anchor / adversary setup was chosen because LLMs tend to generate their
  preferred reading of an issue, so a second agent was set to look for different ones. The adversary does produce
  distinct tests (the path check enforces new code paths), but on these instances **that variety did not translate
  into detection**.
- **Grounding in checks is what pays off.** The parts that matter are the ones that keep the system from trusting LLM
  output: executable answer keys (removing them costs 0.20 in Rule 0) and validating those keys on the buggy code
  (removing it adds false alarms when no gold fix is available). Validation is designed for grounding; in practice
  a single call's keys already hold on the buggy code.
- **Validation on the buggy code helps when no gold fix is available** (Rule 0: 4 false alarms prevented on
  dev48, 1 on eval30); with gold it is redundant.
- **The trace reviewer does not depend measurably on DESA's tests, traces, or even on running code** on this
  sample: R-single 0.967, R-none 0.933, R-noexec 0.933 vs R-full 1.00, all below the threshold.
- **DESA's execution traces did not measurably improve detection.** Rules built on trace differences (B, C) did
  worse than plain key failures on dev48 (0.74 / 0.80 vs 0.83), and the trace reviewer without traces stayed within
  noise. Their shown value is in **explaining** a verdict (e.g. 14404: the trace shows the URL lookup raising
  `Resolver404`), not in detecting it.

**Not shown**
- That the loop or the traces are useless in general: a small benefit (~0.03–0.05) would not be visible at n = 30.
- Anything about the loop's tests beyond detection (coverage, stability, readability were not measured).
- That execution never helps the LLM judge: R-full is at the ceiling (1.00) on dev-sample30, so a small benefit
  cannot be seen; the blind set was not used for the reviewer arms.

**Suggested wording**
- "A single LLM call produced test suites that gave the same rule verdicts as the multi-round generator
  (dev-sample30: Rule 0 0.80 / 0.80, Rule 1 0.87 / 0.87), at a generation cost of $1.69 for 30 instances."
- "Removing the adversary did not reduce detection on any set: no drift case depended on an adversary test."
- "Validating answer keys on the buggy code prevented false alarms when no reference fix was available
  (Rule 0: 0.797 → 0.855 on dev48, 0.777 → 0.808 on the blind set); with a reference fix it was redundant."
- "Replacing the multi-round generator with one LLM call left the trace reviewer within noise (1.00 vs 0.97)."
- "With or without DESA's traces, the reviewer's helper executed about 20 code snippets per instance. Removing the
  traces increased helper requests (3.9 → 5.4 per instance, p = 0.004) but not code execution (p = 0.36), and left
  accuracy within noise (1.00 vs 0.93)."

**Caveats to state**
- Small samples (30, 48); dev48 and dev-sample30 are not blind (all settings were chosen on dev48).
- Drift labels come mostly from one LLM labeller.
- On eval30, drift ≈ unresolved (baseline 0.86); every method lands near it.
- V-single uses a different prompt from the anchor's and one buggy run (Full: 3).
- Filtering a saved suite (V2, V8a) is not identical to a run that never had those tests.
- The reviewer's helper agent executes code in every arm except R-noexec.

---

## 8. Next steps

| Step | Why |
|---|---|
| Reviewer arms on eval30 | the reviewer is not at a ceiling there (0.87) |
| R-execonly (filed) | completes code-only / execution-only / both with one judge |
| V-single on eval30 | turns the V-single result into a blind test of a frozen setup |
| V-single on the rest of dev48 | more instances |
| Unresolved baseline on dev48 | shows whether dev48 escapes the drift ≈ unresolved problem |

---

## 9. Files

| What | Where |
|---|---|
| Plan, decisions, dated results | `desa/analysis/ablation_phase1_plan.md` |
| Sample list | `desa/analysis/sample30_dev.txt` |
| Free ablations (V2, V8a, V2-ctrl, V0) | `desa/analysis/ablation_phase1.py` → `desa_out/eval/ablation_phase1.json` |
| V-single generation (sync / Batch API) | `desa/ablation_single.py`, `desa/ablation_single_batch.py` → `desa_out/ablation_single/<id>/` |
| V-single scoring (untraced) | `desa/analysis/ablation_single_score.py` → `desa_out/eval/ablation_single.json` |
| V-single traced runs + gold check | `desa_out/ablation_single_phase2/`, `desa/analysis/single_gold_check.py` → `desa_out/ablation_single_loop/` |
| V-single rules (evaluate_rules) | `desa/config/ablation_single.yaml` → `desa_out/eval_ablation_single/20261218-154528/` |
| R-none, R-noexec, R-single reviews | `desa_out/review_ablation/{notests,noexec,single}/` |
| Helper-agent tool counts | `desa_out/eval/ablation_rnone_investigator_counts.json` |
| Validation switched off (V-noval) | `desa/analysis/ablation_novalidation.py` |
| Launch scripts | `desa/analysis/run_rnone.sh`, `run_rnoexec.sh`, `run_single.sh`, `run_single_phase2.sh` |
| Reviewer / investigator prompt variants | `desa/prompts/reviewer_notests.md`, `reviewer_noexec.md`, `investigator_noexec.md` |

Main results (`desa_out/phase2/`, `desa_out/eval/2026121*`) were not changed by these ablations. On 2026-12-18 a
V-single Phase 2 run briefly wrote into `desa_out/phase2/` (a config setting was not passed to the workers); all
misplaced runs were moved out and all 78 `latest.txt` pointers were checked against the saved evaluations.
