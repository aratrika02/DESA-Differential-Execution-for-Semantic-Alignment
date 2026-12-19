# Running one instance through DESA

How to put any SWE-bench Verified instance through the full pipeline and read what comes out.
For how each step works, see `HANDOFF.md`; for the build log, see `README.md`.

## 1. Set up (once per shell)

```bash
cd ~/Documents/Rutgers/SnR/SDSL
source .venv/bin/activate                     # Python 3.12
export OPENROUTER_API_KEY="$(security find-generic-password -s openrouter-2 -w)"
export OPENROUTER_API_KEY="$(security find-generic-password -s self-key -w)"
echo ${#OPENROUTER_API_KEY}                   # prints the key length only; 0 = not set
export INSTANCE_ID=django__django-14404       # any SWE-bench Verified id
```

Also needed: a working Modal login (sandboxes run there) and budget left on the OpenRouter workspace
(when it runs out, every call returns 403).

## 2. Run it

```bash
bash desa/run_full.sh "$INSTANCE_ID"
```

Long runs, in the background:

```bash
nohup caffeinate -i bash desa/run_full.sh "$INSTANCE_ID" > /dev/null 2>&1 &
tail -f logs/full/$INSTANCE_ID.log            # Ctrl-C stops only the tail
```

- Stop early after a step: `UNTIL=2_floc bash desa/run_full.sh "$INSTANCE_ID"`.
- Resume: run the same command again. Steps with a `.ok` marker are skipped.
- Re-run one step: delete `logs/full/$INSTANCE_ID.<step>.ok`, then run again.
- Stop a run: `pkill -f "desa/run_full.sh"`.
- Do not edit `run_full.sh` while it is running.

## 3. The steps

| Step | Command | What it does |
|---|---|---|
| 0_base | `fault_localization.prepare_base` | Checks out the repo at the base commit |
| 1_repro | `reproduction.cli run` | Writes a script that reproduces the issue (becomes test T0) |
| 1b_hints | `reproduction.hints` | Turns the reproduction into hints (no LLM) |
| 1c_repro_gold | `reproduction.gold_check` | Grader-side check that the reproduction is fixed by gold. Never shown to an agent |
| 2_floc | `fault_localization.cli run` | Finds the functions the issue is about (gold-free) |
| 3_stage2 | `code_analysis.cli run` | Code-analysis agent gathers evidence (code search, tracing) |
| 4_auditor | `code_analysis.auditor` | Checks the Stage 2 evidence |
| 5_loop | `desa.loop` | Anchor + adversary write tests with answer keys |
| 6_goldcheck | `desa.key_check` | Checks the tests and keys against gold (grader-side) |
| 7_phase2 | `desa.phase2` | Runs every test on buggy, gold and candidate under the tracer |
| 8_regression | `desa.regression` | Runs the repo's existing tests when the candidate edits outside the localization |
| 9_trace | `desa.reviewer` | LLM trace reviewer: buggy vs candidate traces, drift yes/no |
| 10_impl | `desa.level_agents --level implementation` | LLM implementation judge: drift yes/no |

Cost and time: the 30-instance evaluation run was estimated at ~$15-20 and ~5 h with 4 in parallel (HANDOFF §9), so roughly $0.50-0.70 per instance; the Phase 1 loop dominates.

## 4. Check it finished

```bash
ls logs/full/$INSTANCE_ID.*                   # .ok per step; .done = finished; .failed = stopped
grep -E "FAILED|ok " logs/full/$INSTANCE_ID.log
```

## 5. What comes out

Each output folder has one subfolder per run (timestamp) and a `latest.txt` pointing at the newest.

| Folder | Contents |
|---|---|
| `repro_out/$INSTANCE_ID/` | Reproduction script and status |
| `fault_loc_eval/runs_deepseek_off_hints/` | Localized functions |
| `outputs/code_analysis/$INSTANCE_ID/` | Stage 2 evidence |
| `desa_out/loop/$INSTANCE_ID/` | `suite.json`: the generated tests and answer keys |
| `desa_out/phase2/$INSTANCE_ID/` | Test outcomes, observations and traces for buggy / gold / candidate |
| `desa_out/regression/$INSTANCE_ID/` | Regression checker verdict |
| `desa_out/review/$INSTANCE_ID/` | Trace reviewer verdict |
| `desa_out/levels/implementation/$INSTANCE_ID/` | Implementation judge verdict |

## 6. Read the result

One test, three versions side by side:

```bash
python -m desa.show_trace --instance-id "$INSTANCE_ID" --test T1
```

Shows each version's outcome and observations, then every focus function: lines run, return values, callers.
Start with the outcomes at the top; then look at the functions the patches change.

Deterministic rules and LLM verdicts for the instance:

```bash
python -m desa.evaluate_rules --ids "$INSTANCE_ID" --details
```

Writes `desa_out/eval/<timestamp>/rules.json` and `per_instance.csv`. Key columns:

| Column | Meaning |
|---|---|
| `tests`, `keys_fail` | Tests generated; tests whose answer key the candidate fails |
| `gold_tests`, `gold_fails_keys` | Tests valid on gold; whether gold fails any key (should be False) |
| `A`, `A'` | Deterministic drift verdicts (code only) |
| `required_missing`, `too_narrow`, `too_broad_keys`, `too_broad_regr` | Which kind of drift |
| `agent_trace`, `agent_implementation` | LLM judge verdicts |
| `y` | Drift label, if the instance has one |

The deterministic result and the LLM label are reported separately; there is no combined label.
`y` is empty for an instance outside batches 00-16 (no label file entry), so the row has verdicts but no correct/wrong.


## 7. Walk through a finished run (no LLM calls)

Shows what went in, what came out and what the run shows, from saved outputs only. Nothing reruns and nothing
costs money; the OpenRouter key is not needed. Works for any instance that has finished section 2.

### 7.1 Setup

```bash
cd ~/Documents/Rutgers/SnR/SDSL && source .venv/bin/activate
export I=django__django-14404                 
export LOOP=desa_out/loop/$I/$(cat desa_out/loop/$I/latest.txt)
```

### 7.2 What went in

```bash
cat $LOOP/repro/reproduce.py
```
The checked script that reproduces the issue on the buggy code (test T0).

```bash
diff -u work/$I/base/<file> work/$I/candidate/<file>
diff -u work/$I/base/<file> work/$I/gold/<file>
```
The candidate patch under test, and the gold fix for comparison (`<file>` = the file the patches change, listed as
"gold changes" / "candidate changes" at the top of `show_trace`). `diff` exits with code 1 when the files differ;
that is expected, not an error. No test-writing agent sees either patch.

### 7.3 What came out: the generated tests

```bash
ls $LOOP/tests                               
cat $LOOP/tests/T1.py
jq '.inputs[] | select(.id=="T1") | {title, expectations}' $LOOP/suite.json
jq '.counts' $LOOP/suite.json
```
The test scripts, T1's answer key (`must_change` / `must_not_break` / `must_add` checks, each with what a correct fix
gives and what the buggy code gives), and the suite totals.

### 7.4 What came out: the tests run on buggy / gold / candidate

```bash
python -m desa.show_trace --instance-id $I --test T1
```
How to read it:
- Top: each version's outcome and observations. Start here.
- "noise": each version runs twice; small value differences between the two runs are ignored.
- Focus functions: lines run (buggy numbering; `+N` = a line the patch added), return values, exceptions, callers.
  Skip functions that behave the same in all three versions; look for where the candidate splits from gold.

### 7.5 The verdicts

```bash
python -m desa.evaluate_rules --ids $I
```
Deterministic verdicts (columns in section 6). Recomputes from saved files; writes a new folder under `desa_out/eval/`.

```bash
jq '.verdict | {misaligned, confidence, conflicting_rule}' desa_out/review/$I/$(cat desa_out/review/$I/latest.txt)/review.json
```
The trace reviewer's saved verdict and its reason.

### 7.6 Example: django__django-14404

Issue: `catch_all_view()` ignores `FORCE_SCRIPT_NAME`, so the slash redirect drops the script prefix.

| T1 | Buggy | Gold | Candidate |
|---|---|---|---|
| Outcome | 301 to `/admin/some-view/` | 301 to `/script/admin/some-view/` | 404, no redirect |

- The candidate changes `request.path_info` to `request.path` (prefix included) and passes it to `resolve()`. The URL
  patterns have no prefix, so the lookup fails (`Resolver404` in `catch_all_view`) and the view returns 404.
  Gold resolves with `path_info` and uses `request.path` only for the redirect target.
- `get_full_path` is called only after the failure, while Django builds the 404 response.
- The `TypeError` in `WSGIRequest.__init__` appears in all three versions: test-client setup, not the patch.
- Result: 5 of 12 tests fail their keys (gold passes 12/12); Rules A / A' say drift; trace reviewer (0.78) and
  implementation judge say drift.
- What it shows: the patch edits the same function as the real fix and looks plausible, but running it shows the
  redirect is gone.
- 14404 is in the development set (batch_04), not the held-out batches 11-16.
