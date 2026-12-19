"""Experiment 3b: run an Experiment 3 Stage A script unchanged, with 3b's paths.

    python experiment-3b/stage_a/run_exp3_step.py prepare_instance --batch 07
    python experiment-3b/stage_a/run_exp3_step.py reproduce_issue  --batch 07
    python experiment-3b/stage_a/run_exp3_step.py retrieve_context --batch 07
    python experiment-3b/stage_a/run_exp3_step.py score_evidence   --batch 00   (all 48: batches 00-10)

The script experiment-3/stage_a/<step>.py runs as is (same prompts, models, config/stage_a.yaml settings,
sandbox and checks). Only two paths in experiment-3/stage_a/common.py are pointed at this experiment:
  OUT_A   -> experiment-3b/outputs/stage_a/   (instance.json, reproduction.json, retrieved_evidence.json, ...)
  BATCHES -> experiment-3b/exp_population/batches/
Nothing in experiment-3/ is written. The 17 new instances are batches 07-10; batches 00-06 are Experiment 3's
own instances, whose evidence is reused from experiment-3/outputs/stage_a/ (not rerun; instance.json,
reproduction.json and retrieved_evidence.json copied unchanged into experiment-3b/outputs/stage_a/<id>/).
score_evidence runs for all 48 (it reads hypotheses_initial.json and retrieved_evidence.json there).
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

EXP3B = Path(__file__).resolve().parents[1]
STAGE_A3 = EXP3B.parent / "experiment-3" / "stage_a"
STEPS = {"prepare_instance", "reproduce_issue", "retrieve_context", "score_evidence"}
EVIDENCE_STEPS = {"reproduce_issue", "retrieve_context"}   # only the 17 new instances (batches 07-10)

sys.path.insert(0, str(STAGE_A3))
import common  # noqa: E402  (experiment-3/stage_a/common.py)

common.OUT_A = EXP3B / "outputs" / "stage_a"
common.BATCHES = EXP3B / "exp_population" / "batches"

if len(sys.argv) < 2 or sys.argv[1] not in STEPS:
    raise SystemExit(f"usage: run_exp3_step.py {{{'|'.join(sorted(STEPS))}}} --batch NN | --ids ID ...")
step = sys.argv[1]
if step in EVIDENCE_STEPS:
    for arg in sys.argv[2:]:
        if arg in {"00", "01", "02", "03", "04", "05", "06"} or arg.startswith("batch_0") and arg[-1] in "0123456":
            raise SystemExit("batches 00-06 are Experiment 3's instances; their evidence is reused, not rerun")
sys.argv = [str(STAGE_A3 / f"{step}.py")] + sys.argv[2:]
runpy.run_path(str(STAGE_A3 / f"{step}.py"), run_name="__main__")
