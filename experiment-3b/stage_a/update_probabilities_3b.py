"""Experiment 3b, Stage A Steps 3B/3C: p_i(1) for all 48 instances (no LLM).

    python experiment-3b/stage_a/update_probabilities_3b.py

Runs experiment-3/stage_a/update_probabilities.py's run_one() unchanged (z_i = log p_i(0) + lambda * sum_j r_ij,
softmax; same special cases) on experiment-3b/outputs/stage_a/<id>/, twice:
  lambda = 0.25 (Experiment 3's value, for comparison) -> hypotheses_updated_lambda0.25.json, stage_a_output_lambda0.25.json
  lambda = 0.15 (Experiment 3b, owner 2026-11-16)      -> hypotheses_updated.json, stage_a_output.json  (used by Stage B)
"""

from __future__ import annotations

import sys
from pathlib import Path

EXP3B = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP3B.parent / "experiment-3" / "stage_a"))
import common  # noqa: E402

common.OUT_A = EXP3B / "outputs" / "stage_a"
import update_probabilities as up  # noqa: E402  (Experiment 3, unchanged)

LAMBDA_3B, LAMBDA_EXP3 = 0.15, 0.25
BATCHES = EXP3B / "exp_population" / "batches"


def main() -> None:
    ids = [i for f in sorted(BATCHES.glob("batch_*.txt")) for i in f.read_text().split()]
    for iid in ids:
        d = common.instance_dir(iid)
        up.run_one(iid, LAMBDA_EXP3)
        for name in ("hypotheses_updated", "stage_a_output"):
            (d / f"{name}.json").replace(d / f"{name}_lambda{LAMBDA_EXP3}.json")
        print(f"{iid}: lambda {LAMBDA_3B}: {up.run_one(iid, LAMBDA_3B)}")


if __name__ == "__main__":
    main()
