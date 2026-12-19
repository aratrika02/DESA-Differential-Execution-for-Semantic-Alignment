"""Experiment 4g, step 5: gold-grading metrics and the hand-check sheet (no LLM).

    python experiment-4g/gold_metrics.py

A spec item is "violated by gold" when gold's p_violated >= 0.5 (candidate wrong item: spec error or grader error).
Per spec (opus 4b, kimi 4c, qwen 4d), over the instances graded so far:
  items graded, items violated by gold, instances with >= 1 such item (split drift / clean),
  gold flagged: main >= 0.5, spec-only (max p_violated) >= 0.5, via the unrequested-change score only,
  candidate detection on the same spec (AUROC main and spec-only, from 4b / 4c / 4d grades) for comparison,
  overlap: candidate items >= 0.5 that gold also violates (on clean instances these are false alarms an answer-key
  error explains; on drift instances they are catches the key cannot support).
Writes gold_metrics.csv, gold_items.csv (every item: gold p and candidate p) and hand_check.csv (one row per item gold
violates, with item text, quote, basis, gold reason and evidence, candidate p; columns verdict and note left empty:
verdict = spec error / grader error / unclear).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent
SPECS = {"opus": (ROOT / "experiment-4b/outputs/part_a", ROOT / "experiment-4b/outputs/part_b", "dev_versions/grades_deepseek.json"),
         "kimi": (ROOT / "experiment-4c/outputs/part_a", ROOT / "experiment-4c/outputs/part_b", "grades.json"),
         "qwen": (ROOT / "experiment-4d/outputs/part_a", ROOT / "experiment-4d/outputs/part_b", "grades.json")}
T = 0.5


def rj(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def auroc(y, s):
    P = [v for v, c in zip(s, y) if c]; N = [v for v, c in zip(s, y) if not c]
    return sum((p > n) + 0.5 * (p == n) for p in P for n in N) / (len(P) * len(N)) if P and N else None


def main():
    labels = {r["instance_id"]: int(r["y"]) for r in csv.DictReader(open(EXP / "exp_population" / "labels.csv"))}
    ids = [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()]
    out, items_rows, hand = [], [], []
    for name, (sdir, cdir, cname) in SPECS.items():
        done = [i for i in ids if (EXP / "outputs/grades" / name / i / "grades.json").exists()
                and rj(EXP / "outputs/grades" / name / i / "grades.json")["status"] == "ok"]
        if not done:
            print(f"{name}: no gold grades yet"); continue
        n_items = n_bad = 0; inst_bad = {0: 0, 1: 0}; flag = {"main": 0, "spec": 0, "harm_only": 0}
        overlap = {0: 0, 1: 0}; cand_items_hi = {0: 0, 1: 0}
        for i in done:
            g = rj(EXP / "outputs/grades" / name / i / "grades.json")
            c = rj(cdir / i / cname)
            spec = rj(sdir / i / "issue_spec.json")
            text = {x["id"]: x for k in ("postconditions", "invariants") for x in spec[k]}
            gp = {x["item_id"]: x for x in g["grades"]}
            cp = {x["item_id"]: x["p_violated"] for x in c["grades"]}
            bad = [k for k, x in gp.items() if x["p_violated"] >= T]
            n_items += len(gp); n_bad += len(bad); inst_bad[labels[i]] += bool(bad)
            so = max([x["p_violated"] for x in g["grades"]], default=0.0)
            m = g["scores"]["main"]
            flag["main"] += m >= T; flag["spec"] += so >= T; flag["harm_only"] += m >= T and so < T
            hi = [k for k, v in cp.items() if v >= T]
            cand_items_hi[labels[i]] += len(hi); overlap[labels[i]] += len([k for k in hi if k in bad])
            for k, x in gp.items():
                items_rows.append({"spec": name, "instance_id": i, "y": labels[i], "item_id": k,
                                   "gold_p": x["p_violated"], "candidate_p": cp.get(k), "violated_by_gold": x["p_violated"] >= T})
            for k in bad:
                it = text[k]
                hand.append({"spec": name, "instance_id": i, "y": labels[i], "item_id": k, "basis": it.get("basis"),
                             "statement": it["statement"], "issue_quote": it.get("issue_quote"),
                             "gold_p": gp[k]["p_violated"], "gold_reason": gp[k]["reason"],
                             "gold_evidence": " ".join(gp[k]["evidence_ids"]), "candidate_p": cp.get(k),
                             "verdict": "", "note": ""})
        y = [labels[i] for i in ids]
        cand_main = [rj(cdir / i / cname)["scores"]["main"] for i in ids]
        cand_spec = [max([x["p_violated"] for x in rj(cdir / i / cname)["grades"]], default=0.0) for i in ids]
        row = {"spec": name, "instances_graded": len(done), "items_graded": n_items, "items_violated_by_gold": n_bad,
               "share_items": n_bad / n_items if n_items else None,
               "instances_with_bad_item_drift": inst_bad[1], "instances_with_bad_item_clean": inst_bad[0],
               "gold_flagged_main": flag["main"], "gold_flagged_spec_only": flag["spec"],
               "gold_flagged_harm_only": flag["harm_only"],
               "candidate_items_hi_clean": cand_items_hi[0], "of_which_gold_violates_clean": overlap[0],
               "candidate_items_hi_drift": cand_items_hi[1], "of_which_gold_violates_drift": overlap[1],
               "candidate_auroc_main": auroc(y, cand_main), "candidate_auroc_spec_only": auroc(y, cand_spec)}
        out.append(row)
        print(" | ".join(f"{k}={v:.2f}" if isinstance(v, float) else f"{k}={v}" for k, v in row.items()))
    for fname, rows in (("gold_metrics.csv", out), ("gold_items.csv", items_rows), ("hand_check.csv", hand)):
        if rows:
            with open(EXP / fname, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"hand_check.csv: {len(hand)} items to check")


if __name__ == "__main__":
    main()
