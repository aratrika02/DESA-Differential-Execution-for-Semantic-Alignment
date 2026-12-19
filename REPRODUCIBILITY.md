# Reproducibility appendix

## 1. Environment

| | |
|---|---|
| CPU path | Python 3.10-3.12; `requirements-cpu.lock` (PyYAML, networkx, numpy, pytest, matplotlib, pillow and their pins); tested on Python 3.12.10, macOS 15.6 (Apple Silicon, 10 cores; committed `compute*.json`) and Python 3.10.12, Linux aarch64 (4 cores, 4 GB RAM), with identical metrics and verdicts |
| GPU | none |
| Network | only for `pip install`; the gate, the replay and the tests make no network call (`compute.json`: `network_calls: 0`, `llm_calls: 0`) |
| Research path (optional) | Python 3.12, `requirements-research.lock`, OpenRouter API key, Modal account, optionally Benzi; `scripts/setup_research.sh` (README) |

## 2. Commands and measured cost

```bash
pip install -r requirements-cpu.lock
pytest -q                                                    # 26 passed, ~22 s
python -m src.run --config config/smoke.yaml --device cpu    # 0.8 s wall, 71 MB peak
python -m src.evaluate --config config/cpu.yaml --device cpu # 7.7 s wall, 8.0 s CPU, 151 MB peak
python -m utilities.verification.validate --strict experiments/receipt.json
```
Measured on the macOS machine above (`experiments/compute.json`, `compute_smoke.json`); on the Linux VM the evaluation
took about 22 s and 72 MB. Single process, single thread. Budget in the RFP: baseline 4 h on 4 cores / 16 GB, evaluator 2 CPU h.

## 3. What is recomputed, what is replayed, what is not reproduced on CPU

| Level | What | How it is checked |
|---|---|---|
| Recomputed | every rule, score and metric in the report: R_H (Exp 3b) from priors and evidence scores; R_S (Exp 4 family) from item grades; answer-key checks of every DESA test on the stored runs; Rule 0 / Rule 1; regression trigger; LLM label; all confusion matrices, AUROC, balanced accuracy, MCC; ablation variants; gate decisions, injections and receipts | 100 report numbers match `config/report_expected.yaml`; per-instance DESA verdicts equal the saved final evaluations (78 / 78); recomputed scores equal the stored scores in every grades file |
| Replayed from cache | the Exp 4b grading step (the gate's detector): the research code rebuilds each prompt, looks up the stored answer by its cache key (system, prompt, model, parameters, prompt version, attempt) and validates it; the API key is removed first, so a miss cannot call out | 48 / 48 identical prompt hashes, grades and scores |
| Stored, not re-executed | LLM outputs (hypotheses, specs, behaviours, grades, generated tests, judge verdicts) and sandboxed runs (reproduction scripts, Phase 2 test runs, regression-checker test runs) | sha256 of the 2,160 files the replay reads: `experiments/artifacts_manifest.json`; the evaluator stops before computing if any is missing or changed |
| Not included | SWE-bench dataset cache, repository checkouts (`work/`), Docker / Modal images, full execution traces of Phase 2 (1.5 GB; kept only for django-14404, the report's example), agent trajectories, superseded development runs | needed only to re-run the research pipeline, not to reproduce the report |

The trace-difference rules B / C (not used in the report) need the full traces and are not replayed.

## 4. Determinism

- What is reproducible: every metric, every per-instance verdict and every gate decision. They were identical across
  repeated runs and across the two environments above (Python 3.10 on Linux, 3.12 on macOS).
- What is not byte-identical: generated files that record the environment or the run, i.e. timings and peak memory in
  `compute*.json`, the Python version and timestamps in receipts. Gate receipts are identical between runs on the same
  Python version (`tests/test_gate.py`).
- The DESA replay is deterministic (`tests/test_replay.py::test_desa_replay_is_deterministic`); V2-ctrl uses a fixed
  seed (0, 1000 draws).

## 5. Labels

Drift labels are LLM labels (GPT-6 Astra; held-out set: Astra and Opus 5.5 agree), with one owner decision
(`desa/labels_human.csv`: pydata__xarray-6938 = drift). The gate's `experiments/inputs/labels.csv` uses the same
labels (`y`) and keeps the Astra label (`y_astra`). Exp 4c's spec-damage counts use the 22 Astra-labelled drift
instances, as in the report.

## 6. Report numbers

All 104 checked numbers match the report (four rounding / label-set slips were corrected in the report on 2026-12-18).

## 7. Provenance chain

`experiments/inputs/manifest.json` names the research file each gate input was copied from; the test
`test_gate_inputs_come_from_the_research_outputs` checks that each is byte-identical to that file in this repository.
The replay receipt (`experiments/report_replay_receipt.json`) lists every file the replay read with its sha256, the
sha256 of each replay module and of the expected-values file, and the sha256 of the results file.

## 8. Optional API usage (reported separately, not part of the CPU baseline)

Recorded spend per instance (from the stored logs and run notes):

| Step | Per instance |
|---|---|
| DESA test generation (anchor / adversary loop) | mean $0.36, max $0.61 |
| Single-call generator (V-single, Batch API, $1.69 / 30) | $0.056 |
| Trace reviewer: full / no tests / no code execution / single-call traces (per 30) | $0.050 / $0.058 / $0.119 / $0.056 |
| Exp 4b grading (DeepSeek, ~$0.30 per 48) | ~$0.006 |
