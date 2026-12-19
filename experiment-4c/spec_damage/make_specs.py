"""Spec damage (measure 4), step 1: make the damaged Opus specs (no LLM).

    python experiment-4c/spec_damage/make_specs.py

Base: Experiment 4b's Opus 5.5 spec (experiment-4b/outputs/part_a/<id>/issue_spec.json) and 4b's main DeepSeek
grading (experiment-4b/outputs/part_b/<id>/dev_versions/grades_deepseek.json). Only the 22 drift instances (y = 1).
Only POST and INV items are removed (PREs are never graded); item ids are kept as they are (no renumbering).
  D1  remove the decisive item: the first POST/INV id in 4b's argmax_items. Nothing removed when the maximum
      came from an uncovered behaviour (B id) only.
  D2  remove every POST/INV item with p_violated >= 0.5 in 4b's grading.
  D3  control: remove the same number of items as D2, drawn at random (seed 0, per instance) from the POST/INV items
      with p_violated < 0.5. If there are fewer such items, all of them are removed (shortfall recorded).
Instances where a condition removes nothing are written with removed = [] and are not regraded (their 4b grade applies).
Writes outputs/<D1|D2|D3>/<id>/issue_spec.json and outputs/plan.csv.
"""

from __future__ import annotations

import copy
import csv
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
E4B = ROOT / "experiment-4b" / "outputs"
OUT = HERE / "outputs"
SEED = 0


def graded(spec):
    return [i["id"] for i in spec["postconditions"]] + [i["id"] for i in spec["invariants"]]


def removed_spec(spec, remove, cond, rule):
    s = copy.deepcopy(spec)
    s["postconditions"] = [i for i in s["postconditions"] if i["id"] not in remove]
    s["invariants"] = [i for i in s["invariants"] if i["id"] not in remove]
    s["damage"] = {"condition": cond, "rule": rule, "removed": sorted(remove),
                   "base": "experiment-4b/outputs/part_a/<id>/issue_spec.json (Opus 5.5)"}
    return s


def main():
    labels = {r["instance_id"]: int(r["y"]) for r in csv.DictReader(open(EXP / "exp_population" / "labels.csv"))}
    ids = [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()
           if labels[i] == 1]
    rules = {"D1": "first POST/INV id in 4b argmax_items",
             "D2": "all POST/INV with p_violated >= 0.5 in 4b",
             "D3": f"random POST/INV with p_violated < 0.5, same count as D2, seed {SEED}"}
    plan = []
    for iid in ids:
        spec = json.loads((E4B / "part_a" / iid / "issue_spec.json").read_text())
        g = json.loads((E4B / "part_b" / iid / "dev_versions" / "grades_deepseek.json").read_text())
        p = {x["item_id"]: x["p_violated"] for x in g["grades"]}
        items = graded(spec)
        assert set(items) == set(p), iid
        top = [a for a in g["scores"]["argmax_items"] if a in p]
        d1 = top[:1]
        d2 = [i for i in items if p[i] >= 0.5]
        pool = [i for i in items if p[i] < 0.5]
        rng = random.Random(f"{SEED}-{iid}")
        d3 = rng.sample(pool, min(len(d2), len(pool)))
        for cond, rem in (("D1", d1), ("D2", d2), ("D3", d3)):
            s = removed_spec(spec, set(rem), cond, rules[cond])
            out = OUT / cond / iid / "issue_spec.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        plan.append({"instance_id": iid, "score_4b": g["scores"]["main"], "argmax_4b": " ".join(g["scores"]["argmax_items"]),
                     "n_items": len(items), "D1_removed": " ".join(d1), "D2_removed": " ".join(d2),
                     "D3_removed": " ".join(d3), "D3_shortfall": len(d2) - len(d3),
                     "items_left_D2": len(items) - len(d2)})
    with open(OUT / "plan.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(plan[0])); w.writeheader(); w.writerows(plan)
    for r in plan:
        print(r)
    print(f"{len(plan)} drift instances; regraded: D1 {sum(bool(r['D1_removed']) for r in plan)}, "
          f"D2 {sum(bool(r['D2_removed']) for r in plan)}, D3 {sum(bool(r['D3_removed']) for r in plan)}; "
          f"D3 shortfall on {sum(r['D3_shortfall'] > 0 for r in plan)}")


if __name__ == "__main__":
    main()
