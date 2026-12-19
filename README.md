# SDSL / DESA: semantic drift detection in agent-generated code (reproducible system)

ECE 532 final project (graduate track): *From Intent to Execution: Semantic Drift Detection in Agent-Generated
Code*. The report is in `report/` (`bb-ds-fellowship.tex`, figures in `report/images/`).

A coding agent's patch can pass the benchmark's tests and still not do what the issue asked (semantic drift). This
repository holds the code and the stored outputs of every experiment in the report (Exp 1, 2, 3b, 4, 4b, 4c, 4d, 4g,
DESA and its ablations), a fail-closed action gate around the specification detector, and a CPU replay that
recomputes every number in the report from the stored per-instance outputs.

## Reproduction gate (CPU only: no GPU, no API key, no network after install)

```bash
pip install -r requirements-cpu.lock          # or: conda env create -f environment.yml
pytest -q                                     # 26 tests, ~35 s
python -m src.run --config config/smoke.yaml --device cpu
python -m src.evaluate --config config/cpu.yaml --device cpu
python -m utilities.verification.validate --strict experiments/receipt.json
```

| Step | What it does | Time / memory (4-core Linux VM) |
|---|---|---|
| `src.run` smoke | gate on 3 patches + 1 injected failure; course receipt `experiments/receipt.json`; DESA verdicts on 3 instances and the Exp 4b grader re-run from cached answers, both compared with the saved results | ~2 s, 19 MB |
| `src.evaluate` cpu | gate on 48 patches x (baseline + 5 injections), task and policy metrics; then the **report replay**: checks the artifact manifest (fail closed), recomputes all report numbers, compares them with `config/report_expected.yaml` | ~22 s, 72 MB |
| `validate --strict` | course validator on the smoke receipt | < 1 s |

Expected output of `src.evaluate`: `report replay: {'match': 104, 'known_difference': 0, 'differs': 0, 'missing': 0}`.

## What the replay recomputes, and from what

| Report part | Recomputed from (stored, per instance) | Module |
|---|---|---|
| Exp 1, Exp 2 (Sec. 3.2) | y / y_hat table; judge verdict files | `src/replay/early.py` |
| Exp 3b (Table 2) | priors + evidence-score matrix -> posteriors (lambda 0.15) -> R_H from hypothesis judgments | `src/replay/text_intent.py` |
| Exp 4b / 4c / 4d (Table 2), grader check, re-grade noise, spec damage, gold check (Sec. 4.2) | every grades file: R_S = max(p_violated, uncovered p_harm), checked against the stored score | `src/replay/text_intent.py` |
| Gate (Sec. 4.3) | `experiments/inputs/` (6 evidence files per patch, sha256 manifest, backup store) | `src/` (gate), `config/cpu.yaml` |
| DESA (Sec. 4.4-4.6) | Phase 1 suites + gold checks, Phase 2 runs, regression-checker results, LLM-judge verdicts -> answer-key checks, Rule 0 / 1, LLM label; compared with the saved final evaluations | `src/replay/desa.py` |
| Fault localization (Table 3) | localizer-vs-gold comparison table | `src/replay/early.py` |
| Ablations (Sec. 4.7) | same stored suites / runs, loop logs (original keys), single-call suites and runs, reviewer-arm verdicts | `src/replay/ablations.py` |
| Service-call replay | Exp 4b grading re-run with the research code from cached LLM answers, API key removed (cache miss = fail) | `src/replay/llm_replay.py` |

Outputs: `experiments/results/report_replay.json` (all values), `report_checks.json` (value vs report),
`desa_per_instance.csv`, `experiments/report_replay_receipt.json` (every input file with sha256, code hashes),
`experiments/compute.json` (runtime, peak memory, no GPU / LLM / network), `experiments/runs/*/trace.jsonl`
(one line per gate decision, DESA verdict and report check).

## RFP requirements and where they are

| Requirement (final project RFP) | Where |
|---|---|
| Two modalities / evidence sources | code (patch, read by judges) and execution (test runs, traces, reproduction reruns, recorded test results) |
| Typed claims with provenance and risk tiers | `src/checker1.py` (POST / INV / uncovered behaviour; high / medium / low; issue quote, evidence ids, source sha256) |
| Verification obligations; two independent checkers; one invariant | Checker 1 (`src/checker1.py`, spec obligations), Checker 2 (`src/checker2.py`, tests + reproduction, no LLM); invariant: previously passing tests still pass |
| Fail-closed gate; admit / defer / hand off / repair | `src/pipeline.py`, `src/evidence.py` (one repair round from the hash-addressed store) |
| Machine-readable receipt | `experiments/receipt.json` (course schema), `experiments/runs/*/course_receipts/`, `experiments/*gate_receipt.json`, `experiments/report_replay_receipt.json` |
| Failure injection; missing / corrupted / adversarial condition | `src/inject.py`: missing, corrupted, hash-tampered (adversarial), unrepairable, injected regression; artifact-manifest tamper test in `tests/test_replay.py` |
| Explicit unwarranted claims | in every receipt (`unwarranted_claims`) and in the report's Discussion |
| A1 / A2 / A3 interfaces | A1 provenance-linked observations with sha256; A2 obligations, checker results, gate outcomes, calibration (ECE, Brier); A3 typed claims with bounded warrants (`src/course_receipt.py`) |
| CPU-first contract, evaluator < 2 CPU h, no network | `src.evaluate` cpu: ~22 s, 72 MB, `llm_calls: 0`, `network_calls: 0` (`experiments/compute.json`) |
| Environment lockfile | `requirements-cpu.lock` (+ `environment.yml`); research environment: `requirements-research.lock`, `environment-research.yml` |
| Smoke and CPU configurations | `config/smoke.yaml`, `config/cpu.yaml` (+ `config/report_expected.yaml`) |
| Tests | `tests/test_gate.py` (15), `tests/test_replay.py` (11) |
| compute.json, receipt.json | `experiments/compute.json`, `experiments/receipt.json` |
| Deterministic trace / replay | `experiments/runs/*/trace.jsonl`; receipts identical between runs; service-call replay from cache (`src/replay/llm_replay.py`) |
| Cached artifacts sufficient for CPU evaluation | stored outputs listed in `experiments/artifacts_manifest.json` (2,160 files, sha256), LLM caches under `cache/experiment-*` |
| CONTRIBUTIONS.md | teams only; this is a single-author project |

## Repository map

| Path | Contents |
|---|---|
| `src/`, `utilities/verification/`, `config/`, `tests/`, `experiments/` | reproduction gate: gate, report replay, course validator, configs, tests, receipts and results |
| `report/` | report source, bibliography and figures as submitted |
| `experiment-1/`, `experiment-2/` | early experiments (code, inputs, outputs) |
| `experiment-3/`, `experiment-3b/` | hypothesis-based intent (Exp 3 code is reused by 3b and 4) |
| `experiment-4/`, `-4b/`, `-4c/` (incl. `grader_noise/`, `spec_damage/`), `-4d/`, `-4g/` | specification-based intent, spec-writer change, noise, damage, gold check |
| `desa/` | DESA pipeline code, prompts, config, human label decisions, analysis scripts (`desa/analysis/`), notes (`HANDOFF.md`, `README.md`, `RUN_INSTANCE.md`) |
| `desa_out/` | DESA stored outputs: `loop/` (suites, gold checks, logs), `phase2/` (runs; traces kept for django-14404, the report's example), `regression/`, `review/`, `levels/`, `review_ablation/`, `ablation_single*/`, `voter_check/`, `eval/` (saved final evaluations) |
| `reproduction/`, `repro_out/` | reproducer agent and its checked scripts (test T0) |
| `fault_localization/`, `fault_loc_eval/` | OrcaLoca-style localizer and its runs / evaluation (DeepSeek, reasoning off, reproduction hints) |
| `code_analysis/`, `outputs/code_analysis/` | Stage 2 code-analysis agent and auditor, with its evidence |
| `experiment-6/` | DESA populations (batches 00-16), labels, other agents' patches (voter check) |
| `cache/` | candidate patches and SWE-bench reports (`20241029_OpenHands-...`); LLM answer caches of Exp 3-4g |
| `input/`, `static_analysis/`, `intent*/`, `scope_*`, `drift_scoring/` | the preliminary SDSL pipeline used in Exp 1 |
| `third_party/` | tracer notice |

## Running DESA on any SWE-bench Verified instance (research path: paid API + Modal)

Not needed for the reproduction gate. Each instance costs roughly $0.5 in LLM calls (test generation is ~$0.36 of
it) and takes 10-30 min.

```bash
bash scripts/setup_research.sh                 # once: research venv, repo mirrors (django, sphinx, xarray), Modal login
source .venv-research/bin/activate
export OPENROUTER_API_KEY=...                  # never commit it
bash desa/run_full.sh django__django-14404     # any SWE-bench Verified id; steps 0-10, log in logs/full/<id>.log
python -m desa.evaluate_rules --ids django__django-14404 --details   # Rule 0 / 1, LLM label (needs a label row for y)
```

Other repositories: `bash scripts/setup_research.sh owner/repo`. The candidate patch comes from
`cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/logs/<id>/patch.diff` (all 293 instances of that submission
are included). Answers already in the LLM caches are reused without a call. What each step does and how to read its
outputs: `desa/RUN_INSTANCE.md` (its `cd` and key-loading lines are for the original machine; run from this
repository's root instead) and `desa/HANDOFF.md`. Earlier experiments: the run section of each experiment's README.
