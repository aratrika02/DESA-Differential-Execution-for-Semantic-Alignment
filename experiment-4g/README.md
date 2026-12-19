# Experiment 4g: gold-patch behaviors and grading (measure 1)

Question: a correct answer key should pass the real fix. Grading the gold patch against each spec (Opus 4b, Kimi 4c,
Qwen 4d) shows which spec items the real fix "violates" (candidate wrong items) without asking the grader to judge the
spec. Set up 2026-12-10. Owner's choices: full pipeline for gold (as for candidates); grade against all three specs;
one grading run per spec; hand-check every flagged item.

## Steps
| Step | What | Model | Runs |
|---|---|---|---|
| 0 `prepare_gold.py` | gold diff -> `gold_patch/<id>.json` (SWE-bench Verified `patch`, code only; `test_patch` not used) | none | done 2026-12-10 (48) |
| 2a `part_b/analyze_patch.py` | search agent on the repo with **gold** applied | GLM 5.3 + Modal | once per instance |
| 2b `part_b/rerun_reproduction.py` | Exp 3b reproduction replayed before vs gold | none, Modal | once |
| 3 `part_b/batch_behaviors.py` | gold's behaviors from gold diff + 2a evidence + 2b runs | **GPT-6.2 Sol Pro, Batch API** (owner, 2026-12-10) | once |
| 4 `grade_gold.py --spec opus|kimi|qwen` | gold vs each spec (specs from 4b / 4c / 4d) | DeepSeek V4.1 Flash, `grade-v3` | once per spec |
| 5 `gold_metrics.py` | wrong items per spec, gold flagged, overlap with candidate flags; writes `hand_check.csv` | none | after grading |

Steps 2a-3 never see a spec, so one set of gold behaviors serves all three specs.

## Same as the candidate pipeline
Scripts, frozen prompts (`patch-analysis-v1`, `patch-behaviors-v1`, `grade-v3`), models and settings copied from
experiment-4c unchanged, except:
| File | Change |
|---|---|
| `config/part_b.yaml` | `patch_source: experiment-4g/gold_patch/{instance_id}.json` |
| `part_b/analyze_patch.py` | accepts `apply_status: "gold"` (gold patches were not applied in Exp 3); whether gold applies is checked in the sandbox (`git apply --check`) before the agent starts |
| all scripts | `experiment-4c` -> `experiment-4g` (outputs, LLM cache `cache/experiment-4g/llm/...`) |

Checks (2026-12-10, no API calls, no sandbox): `prepare_gold.py` wrote 48 gold patches (base_commit equals experiment-3b's
for all; no test files); 11/11 tests pass; `analyze_patch.py --dry-run` builds 48 prompts, and they contain the gold diff,
not the candidate diff (checked on django-14559 and xarray-6721).

## Run (from the SDSL root, venv on, key loaded, Modal logged in)
```bash
cat experiment-4g/exp_population/batches/batch_{00..10}.txt \
  | caffeinate -i xargs -n 1 -P 4 python experiment-4g/part_b/analyze_patch.py --ids          # 2a (GLM, Modal)
cat experiment-4g/exp_population/batches/batch_{00..10}.txt \
  | caffeinate -i xargs -n 1 -P 4 python experiment-4g/part_b/rerun_reproduction.py --ids     # 2b (Modal, no LLM)
python experiment-4g/part_b/batch_behaviors.py submit                 # 3 (GPT-6.2 Sol Pro, Batch API)
python experiment-4g/part_b/batch_behaviors.py status  --job <job>     # until "completed" (up to 24 h)
python experiment-4g/part_b/batch_behaviors.py collect --job <job>     # writes patch_behaviors.json; submit again retries failures
```
2a and 2b have no LLM cache: rerunning them starts the agent / sandbox again and overwrites their outputs. Rerun only
instances that failed (`--ids <id>`). Estimated cost: ~$2-3 GLM, ~$3 Sol, plus Modal time.

## Step 4: grading gold against each spec (built 2026-12-10)
`grade_gold.py` uses the grading functions of experiment-4c (copied in `part_b/grade_spec.py`), frozen `grade-v3`,
DeepSeek V4.1 Flash, reasoning high; only the patch (gold), its behaviors and runs (4g) differ from the candidate grading.
Check (`--check`, no API calls): with the candidate inputs, the same code rebuilds all candidate grading prompts
byte-identical to the recorded ones: opus 48/48 (4b), kimi 48/48 (4c), qwen 48/48 (4d).
Cache `cache/experiment-4g/llm/B3_grades_gold` (variant `<spec>-attempt<n>`); outputs `outputs/grades/<spec>/<id>/grades.json`.

```bash
for s in opus kimi qwen; do
  cat experiment-4g/exp_population/batches/batch_{00..10}.txt \
    | caffeinate -i xargs -n 1 -P 8 python experiment-4g/grade_gold.py --spec $s --ids
done
python experiment-4g/gold_metrics.py
```
A spec item counts as violated by gold when gold's p_violated >= 0.5. Every such item goes to `hand_check.csv`
(item text, quote, basis, gold reason and evidence, candidate p) for a hand verdict: spec error / grader error / unclear.

## Step 3 model (owner's decision, 2026-12-10)
Gold behaviors are extracted by **GPT-6.2 Sol Pro** (`openai/gpt-6.2-sol-pro:batch`) through OpenRouter's Batch API
(`part_b/batch_behaviors.py`, submit / status / collect / recheck, pattern of experiment-5's batch_generate.py), with the
frozen `patch-behaviors-v1` prompt and the same checks (`validate` from infer_patch_behaviors.py). Settings in
`config/part_b.yaml` `behaviors_batch`: reasoning high, max_tokens 128,000 (pro mode reasons much longer; candidates used
32,000). Sent parameters: max_tokens, JSON mode, reasoning effort high (no temperature: not supported).
**Limitation:** the candidate behaviors (4/4b/4c/4d) were extracted by `openai/gpt-5.6-sol`. Spec-vs-spec comparisons
(Opus / Kimi / Qwen against the same gold behaviors) are unaffected; gold-vs-candidate comparisons and the absolute
number of items gold violates may partly reflect the different extractor.
Do not use `part_b/infer_patch_behaviors.py` for gold (it would call GPT-5.6 Sol through the normal API).

## Candidate behaviors with the same model (owner, 2026-12-10)
`batch_behaviors.py submit --patch candidate` re-extracts the CANDIDATE behaviors with GPT-6.2 Sol Pro (Batch API),
from the candidate diff (experiment-3b stage_b) and 4b's 2a/2b outputs (read only). Writes
`outputs/candidate_behaviors/<id>/patch_behaviors.json`; 4b/4c/4d files are not touched. Check (2026-12-10, no API
call): the 48 candidate prompts are byte-identical to the ones GPT-5.6 Sol received in 4b (prompt sha256 48/48), so
only the model differs. To use these behaviors, the candidates must be regraded against each spec (not built yet).

## Fix (2026-12-10): reproduction transcript location
`part_b/rerun_reproduction.py` read the reproduction transcript from experiment-3b only. Exp 3b did not copy it for
the 31 Exp 3 instances (noted in experiment-4b/README.md), so the first batch-00 run stopped with FileNotFoundError.
The script now falls back to experiment-3/outputs/stage_a/<id>/reproduction_transcript.json. Checked: transcripts found
for all 48 (17 in 3b, 31 in 3); for the 31, instance.json and reproduction.json are byte-identical between 3 and 3b.
The 2a (agent) outputs of batch 00 were not affected.

## Model change (owner, 2026-12-10, later the same day)
Behaviors (gold and candidate) now use **`openai/gpt-6.2-sol:batch`** (not Pro), max_tokens 32,000 (as the candidates'
4b run). The earlier sections that name GPT-6.2 Sol Pro / 128,000 are superseded. The 4-instance test batch
`candidate_behaviors_20261210-192205` was sent to `gpt-6.2-sol-pro:batch`; `collect` now refuses jobs whose model differs
from the configured one, so its answers are not written into the behavior files (check its cost with `status`).

## Check change (owner, 2026-12-10): "PATCH" accepted as an evidence id
First gold batch (`gold_behaviors_20261210-195038`, $0.56): 5 ok, 43 failed, every error "unknown evidence ids ['PATCH']".
The frozen prompt tells the model "patch lines are in the PATCH"; GPT-6.2 Sol cites "PATCH", GPT-5.6 Sol (4b) never did,
and the check accepted only P and R ids. `batch_behaviors.py` now accepts "PATCH" (the grader already does); the prompt and
all other checks are unchanged. `recheck` on the saved batch response (no API call) then passes 48/48.
