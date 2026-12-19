"""Spec damage (measure 4), step 3: metrics (no LLM).

    python experiment-4c/spec_damage/damage_metrics.py

For the 22 drift instances, per condition (4b = undamaged Opus spec, D1, D2, D3): score.main (regraded where the
condition removed items, 4b's grade otherwise), spec-only score (max p_violated over the remaining POST/INV; empty if
none left), side-effects score (max p_unrequested_harm). Recall at t = 0.5 / 0.4 / 0.1, mean main score, and how many
of the misses are still caught by the side-effects term. AUROC uses the 26 clean instances' 4b scores unchanged
(only drift instances are damaged). Grader-noise band for reference: experiment-4c/grader_noise (AUROC 0.94-0.97).
Writes damage_scores.csv and damage_metrics.csv.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
E4B = ROOT / "experiment-4b" / "outputs" / "part_b"
sys.path.insert(0, str(EXP / "analysis"))
from metrics_4c import auroc  # noqa: E402

CONDS = ("4b", "D1", "D2", "D3")


def parts(g):
    s = g["scores"]
    spec_only = max([x["p_violated"] for x in g["grades"]], default=None)
    return round(s["main"], 6), spec_only, s.get("side_effects")


def main():
    labels = {r["instance_id"]: int(r["y"]) for r in csv.DictReader(open(EXP / "exp_population" / "labels.csv"))}
    ids = [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()]
    drift = [i for i in ids if labels[i] == 1]
    clean_scores = [round(json.loads((E4B / i / "dev_versions" / "grades_deepseek.json").read_text())["scores"]["main"], 6)
                    for i in ids if labels[i] == 0]
    rows, missing = [], []
    for i in drift:
        ref = json.loads((E4B / i / "dev_versions" / "grades_deepseek.json").read_text())
        r = {"instance_id": i}
        for c in CONDS:
            if c == "4b":
                g, regraded = ref, False
            else:
                spec = json.loads((HERE / "outputs" / c / i / "issue_spec.json").read_text())
                gp = HERE / "outputs" / c / i / "grades.json"
                if not spec["damage"]["removed"]:
                    g, regraded = ref, False
                elif gp.exists() and json.loads(gp.read_text())["status"] == "ok":
                    g, regraded = json.loads(gp.read_text()), True
                else:
                    missing.append((c, i)); r[f"{c}_main"] = None; continue
                r[f"{c}_removed"] = " ".join(spec["damage"]["removed"])
            m, so, se = parts(g)
            r.update({f"{c}_main": m, f"{c}_spec_only": so, f"{c}_side_effects": se, f"{c}_regraded": regraded})
        rows.append(r)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(HERE / "damage_scores.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
    out = []
    print(f"{'cond':5} {'n':>3} {'regraded':>8} {'mean':>5} {'rec@.5':>6} {'rec@.4':>6} {'rec@.1':>6} {'AUROC48':>7} "
          f"{'misses@.5 caught only by side effects? (spec-only<.5 but main>=.5)':>10}")
    for c in CONDS:
        have = [r for r in rows if r.get(f"{c}_main") is not None]
        s = [r[f"{c}_main"] for r in have]
        rec = {t: sum(v >= t for v in s) / len(s) for t in (0.5, 0.4, 0.1)}
        rescued = sum(r[f"{c}_main"] >= 0.5 and (r[f"{c}_spec_only"] is None or r[f"{c}_spec_only"] < 0.5) for r in have)
        au = auroc([1] * len(s) + [0] * len(clean_scores), s + clean_scores)
        o = {"condition": c, "n": len(have), "regraded": sum(bool(r.get(f"{c}_regraded")) for r in have),
             "mean_main": sum(s) / len(s), "recall_t0.5": rec[0.5], "recall_t0.4": rec[0.4], "recall_t0.1": rec[0.1],
             "auroc_48": au, "flagged_by_side_effects_only_t0.5": rescued}
        out.append(o)
        print(f"{c:5} {o['n']:>3} {o['regraded']:>8} {o['mean_main']:>5.2f} {rec[0.5]:>6.2f} {rec[0.4]:>6.2f} {rec[0.1]:>6.2f} "
              f"{au:>7.3f} {rescued:>10}")
    with open(HERE / "damage_metrics.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    if missing:
        print("not graded yet:", missing)


if __name__ == "__main__":
    main()
