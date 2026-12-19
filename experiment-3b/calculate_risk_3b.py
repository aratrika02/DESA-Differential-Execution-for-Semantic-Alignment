"""Experiment 3b, Stage B Step 3: R(P) = sum_i p_i(1) * (1 - q_i) for all 48 instances (no LLM).

    python experiment-3b/calculate_risk_3b.py

Uses experiment-3/stage_b/calculate_risk.py unchanged, with 3b's folders, twice:
  lambda = 0.15 (Experiment 3b): run_one() -> outputs/stage_b/<id>/stage_b_output_no_obligations.json
  lambda = 0.25 (for comparison with Experiment 3): calculate_risk() on stage_a_output_lambda0.25.json
                -> outputs/stage_b/<id>/stage_b_output_no_obligations_lambda0.25.json
Also writes outputs/risk_summary.csv (instance, batch, y, K, R at both lambdas).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

EXP3B = Path(__file__).resolve().parent
ROOT = EXP3B.parent
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_b"))
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))
import common  # noqa: E402
import common_b  # noqa: E402

common.OUT_A = EXP3B / "outputs" / "stage_a"
common_b.OUT_B = EXP3B / "outputs" / "stage_b"
import calculate_risk as cr  # noqa: E402  (Experiment 3, unchanged)

BATCHES = EXP3B / "exp_population" / "batches"


def main() -> None:
    y = {r["instance_id"]: r["y"] for r in csv.DictReader(open(EXP3B / "exp_population" / "labels.csv"))}
    rows = []
    for f in sorted(BATCHES.glob("batch_*.txt")):
        for iid in f.read_text().split():
            line = cr.run_one(iid)
            d = common_b.b_dir(iid)
            jud = common.read_json(d / "hypothesis_judgments_no_obligations.json")
            r25 = None
            if jud["status"] == "ok":
                sa = common.read_json(common.instance_dir(iid) / "stage_a_output_lambda0.25.json")
                hyps = [{"id": h["id"], "posterior": h["posterior"]} for h in sa["hypotheses"]]
                res = cr.calculate_risk(hyps, {j["hypothesis_id"]: j["judgment"] for j in jud["judgments"]})
                r25 = res["risk"]
                common.write_json(d / "stage_b_output_no_obligations_lambda0.25.json",
                                  {"instance_id": iid, "lambda": 0.25, "status": "ok", **res})
            r15 = common.read_json(d / "stage_b_output_no_obligations.json").get("risk")
            rows.append({"instance_id": iid, "batch": f.stem, "y": y.get(iid, ""), "K": len(jud.get("judgments", [])),
                         "R_lambda0.15": "" if r15 is None else round(r15, 4),
                         "R_lambda0.25": "" if r25 is None else round(r25, 4)})
            print(f"{iid}: {line}" + ("" if r25 is None else f"  | lambda 0.25: R = {r25:.3f}"))
    with open(EXP3B / "outputs" / "risk_summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {EXP3B / 'outputs' / 'risk_summary.csv'}")


if __name__ == "__main__":
    main()
