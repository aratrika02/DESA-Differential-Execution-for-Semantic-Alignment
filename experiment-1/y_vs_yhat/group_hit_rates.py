"""Hit rates of y_hat and y1_hat by group (test-failure category a / b / c).

    hit rate    = misaligned (y=1) patches flagged / misaligned patches in the group  (recall)
    false alarm = aligned (y=0) patches flagged / aligned patches in the group

y_hat flags when intent gap > 0; y1_hat flags when the verdict is gold_more_aligned.
Instances: the 17 in joined.csv (all have y, y_hat and y1_hat).
Category: a = fails only FAIL_TO_PASS, b = fails only PASS_TO_PASS, c = fails both.

    python3 experiment-1/y_vs_yhat/group_hit_rates.py   -> group_hit_rates.csv
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = {"a": "a: fails F2P only", "b": "b: fails P2P only", "c": "c: fails both"}

j = {r["instance_id"]: r for r in csv.DictReader((HERE / "joined.csv").open())}
v = {r["instance_id"]: r for r in csv.DictReader((HERE / "y1hat.csv").open())}
rows = [{"id": i, "category": r["category"], "repo": i.split("__")[0].replace("sphinx-doc", "sphinx").replace("pydata", "xarray"),
         "y": int(r["y"]), "yhat": float(r["yhat"]) > 0, "y1": v[i]["y1_hat"] == "1"} for i, r in j.items()]

def frac(k, n):
    return f"{k}/{n}" if n else "-"

out = []
for kind, key, groups in (("category", "category", ["a", "b", "c"]),):
    for g in groups + ["all"]:
        s = [r for r in rows if g == "all" or r[key] == g]
        pos = [r for r in s if r["y"] == 1]; neg = [r for r in s if r["y"] == 0]
        out.append({"grouping": kind, "group": NAME.get(g, g) if kind == "category" else g, "n": len(s),
                    "misaligned": len(pos), "aligned": len(neg),
                    "y_hat_hit": frac(sum(r["yhat"] for r in pos), len(pos)),
                    "y1_hat_hit": frac(sum(r["y1"] for r in pos), len(pos)),
                    "y_hat_false_alarm": frac(sum(r["yhat"] for r in neg), len(neg)),
                    "y1_hat_false_alarm": frac(sum(r["y1"] for r in neg), len(neg)),
                    "y_hat_missed": ";".join(r["id"].split("__")[1] for r in pos if not r["yhat"]),
                    "y1_hat_missed": ";".join(r["id"].split("__")[1] for r in pos if not r["y1"])})
with (HERE / "group_hit_rates.csv").open("w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
for o in out:
    print(o)
