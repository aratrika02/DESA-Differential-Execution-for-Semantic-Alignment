# Experiment 4c: Experiment 4b with a different spec writer (Kimi K2.6)

Experiment 4b (`experiment-4b/`) rerun with one change: the Part A issue spec is written by
**Kimi K2.6** (`moonshotai/kimi-k2.6`) instead of Opus 5.5. Everything else is Experiment 4b's:
same 48 instances, labels, frozen prompts, patch evidence, reproduction reruns, patch behaviors, grader model
(DeepSeek V4.1 Flash) and thresholds. Question: how much does Experiment 4b's result depend on the spec writer?
Set up 2026-12-10.

## Population
Same 48 instances, batches and labels as Experiment 4b (`exp_population/`, copied unchanged): 22 drift, 26 clean
(batches 00-06 = Experiment 4's 31; batches 07-10 = Experiment 3b's 17 new instances, all clean).

## What is rerun and what is reused
| Step | Sees the spec? | In 4c |
|---|---|---|
| 1a reproduction, 1b retrieval (`experiment-3b/outputs/stage_a/`) | no | reused (read from Experiment 3b, as in 4b) |
| **1c spec (Part A)** | writes it | **rerun with Kimi K2.6**, frozen `issue-spec-v2` |
| 2a patch-analysis agent (`patch_evidence.json`, `patch_analysis_transcript.json`) | no | reused: copied from 4b |
| 2b reproduction replay (`reproduction_rerun.json`) | no | reused: copied from 4b |
| 3 patch behaviors, Sol (`patch_behaviors.json`) | no | reused: copied from 4b |
| **4 grading** | yes | **rerun**, DeepSeek V4.1 Flash, frozen `grade-v3`, against the Kimi spec |
| 5 scores / metrics | - | recomputed (`analysis/metrics_4c.py`) |

Each `outputs/part_b/<id>/` holds the four copied files and `COPIED_FROM_EXPERIMENT_4B.txt`. Grades are not copied.

## Decisions (2026-12-10)
| Decision | Choice |
|---|---|
| Spec writer | `moonshotai/kimi-k2.6`, reasoning high, max_tokens 32,000, up to 3 attempts (as 4b). Final choice by the owner (2026-12-10), after Kimi K3.1 Pro and Kimi K2.7 Code were considered |
| Spec prompt | `issue-spec-v2`, unchanged (sha256 lock in `config/part_a.yaml`). Rendered prompts for all 48 checked byte-identical to 4b's (`--dry-run`, 2026-12-10) |
| Grader | DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash-1017`), reasoning high, `grade-v3`. Set in `config/part_b.yaml` (4b set it on the command line), so `grade_spec.py` writes the main result to `grades.json` |
| Thresholds | t = 0.5 (main), also 0.1 and 0.4; fixed before any 4c result (same as 4b) |
| Runs per instance | 1 |

## Code changes against Experiment 4b
| File | Change |
|---|---|
| `config/part_a.yaml` | spec model `moonshotai/kimi-k2.6` (was `anthropic/claude-opus-5.5`) |
| `config/part_b.yaml` | grading model `deepseek/deepseek-v4.1-flash-1017` (was Opus; 4b used `--model` on the command line) |
| all scripts | `experiment-4b` -> `experiment-4c` (usage lines, output folder, LLM caches `cache/experiment-4c/llm/...`) |
| `analysis/metrics_4c.py` | from `metrics_4b.py`; methods exp4c (Kimi spec, DeepSeek), exp4b (Opus spec, DeepSeek), exp3b (R(P), lambda 0.15) |

Prompts and tests unchanged. Checks (2026-12-10, no API calls): 17/17 tests pass; `--dry-run` builds all 48 Part A prompts;
`metrics_4c.py` reproduces 4b's numbers for the exp4b column (AUROC 0.94, 22/3/0/23 at t = 0.5) and 3b's (0.90).

**Do not run** `part_b/analyze_patch.py`, `rerun_reproduction.py` or `infer_patch_behaviors.py` here: they are copied only
because `grade_spec.py` imports from them. The first two have no LLM cache and would overwrite the reused files.

## Run
From the SDSL root on the Mac (`.venv` active, `OPENROUTER_API_KEY` set). No Modal needed.

```bash
python experiment-4c/part_a/generate_spec.py --batch 00                                  # optional first look: 4 dev specs
for b in 00 01 02 03 04 05 06 07 08 09 10; do python experiment-4c/part_a/generate_spec.py --batch $b; done   # Part A: spec (Kimi)
for b in 00 01 02 03 04 05 06 07 08 09 10; do python experiment-4c/part_b/grade_spec.py --batch $b; done      # step 4: grading (DeepSeek)
python experiment-4c/analysis/metrics_4c.py
```

Cached calls are not repeated, so the batch_00 line can be run first and the loop afterwards.
Estimated cost (OpenRouter prices cached 2026-11-23): Kimi K2.6 $0.65 / $3.41 per million input / output tokens.
Input for 48 specs ~217k tokens (4b counts) ~ $0.14; output ~ $0.31 at Opus length (~1.9k tokens per call), ~ $1.30 at 8k,
~ $5.25 if every call hits 32k. DeepSeek grading about $0.30.

## Known differences and limitations
| Item | Effect |
|---|---|
| Temperature | The shared `llm.py` sends temperature 0 when the model supports it. Kimi K2.6 does (Opus 5.5 did not), so Kimi gets temperature 0 and Opus did not. Token limit is sent as `max_tokens` (Opus: `max_completion_tokens`) |
| Prompt tuned on Opus | `issue-spec-v2` was developed on batch_00 with Opus. Kimi may fail the format checks (verbatim quotes, ids, `given`) more often; failed attempts are retried up to 3 times |
| Spec writer model | K2.6 is from the older K2 line (OpenRouter describes it as aimed at long coding tasks and agents); the spec step writes behavioral conditions in prose. 4c compares spec writers, not only model families: a weaker or differently tuned writer is mixed into any difference from 4b |
| Context | K2.6 has a 262k context window; the largest Part A prompt is ~8k tokens |
| Grader picked after Exp 4 | As in 4b: DeepSeek became the grader after its Exp 4 results were seen |
| Easy negatives | As in 4b: the 17 new instances were selected to be clean |
