"""Phase 1 ablation (plan: desa/analysis/ablation_phase1_plan.md). Recomputes Rule 0 / Rule 1 from saved
evaluations after removing tests from each suite. No reruns, no LLM calls.
Usage: python desa/analysis/ablation_phase1.py"""
import json, random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVALS = {"dev48": "desa_out/eval/20261213-215348", "eval30": "desa_out/eval/20261214-010713",
         "dev-sample30": "desa_out/eval/20261213-215348"}
SAMPLE = set((ROOT / "desa/analysis/sample30_dev.txt").read_text().split())
DRAWS = 1000


def load(ev, only=None):
    rows = []
    for i in json.loads((ROOT / ev / "rules.json").read_text())["instances"]:
        if i.get("status") != "ok" or i.get("y") is None or (only and i["instance_id"] not in only):
            continue
        suite = json.loads((ROOT / json.loads((ROOT / i["phase2"] / "focus.json").read_text())["suite"]).read_text())
        rnd = {x["id"]: x.get("round") for x in suite["inputs"]}
        for t in i["tests"]:
            t["round"] = rnd.get(t["test"])
        rows.append(i)
    return rows


def rules(i, keep):
    ts = [t for t in i["tests"] if keep(t) and not t.get("status")]
    gf = set(i["gold_failing_tests"])
    reg = i["regression"] == "yes"
    A = any(t.get("keys_failed") for t in ts)
    Ap = any(t.get("keys_failed") and t["test"] not in gf for t in ts)
    return {"R0": A or reg, "R1": Ap or reg}


def conf(rows, preds):
    c = {"TP": 0, "FP": 0, "FN": 0, "TN": 0}
    for i, p in zip(rows, preds):
        c[("T" if p == bool(i["y"]) else "F") + ("P" if p else "N")] += 1
    pos, neg = c["TP"] + c["FN"], c["TN"] + c["FP"]
    c["bal"] = round((c["TP"] / pos + c["TN"] / neg) / 2, 3)
    return c


VARIANTS = {
    "Full": lambda t: True,
    "V2 anchor only": lambda t: t["role"] != "adversary",
    "V8a anchor rnd1": lambda t: t["role"] != "adversary" and (t["role"] != "anchor" or t["round"] == 1),
    "V0 no tests": lambda t: False,
}

out = {}
for name, ev in EVALS.items():
    rows = load(ev, SAMPLE if name == "dev-sample30" else None)
    print(f"\n=== {name}: {len(rows)} instances ({sum(i['y'] for i in rows)} drift)")
    full = {r: [rules(i, VARIANTS['Full'])[r] for i in rows] for r in ("R0", "R1")}
    for r, key in (("R0", "A2"), ("R1", "A'+A2")):   # sanity: Full must reproduce the saved rule results
        assert full[r] == [bool(i["rules"][key]) for i in rows], f"{name} {r} does not reproduce saved results"
    print(f"{'variant':18s} {'rule':4s} {'TP':>3s} {'FP':>3s} {'FN':>3s} {'TN':>3s} {'bal':>6s}  flips vs Full (right->wrong | wrong->right)")
    out[name] = {}
    for v, keep in VARIANTS.items():
        for r in ("R0", "R1"):
            p = [rules(i, keep)[r] for i in rows]
            c = conf(rows, p)
            rw = [i["instance_id"].split("__")[-1] for i, a, b in zip(rows, full[r], p) if a == bool(i["y"]) and b != bool(i["y"])]
            wr = [i["instance_id"].split("__")[-1] for i, a, b in zip(rows, full[r], p) if a != bool(i["y"]) and b == bool(i["y"])]
            print(f"{v:18s} {r:4s} {c['TP']:3d} {c['FP']:3d} {c['FN']:3d} {c['TN']:3d} {c['bal']:6.3f}  {rw} | {wr}")
            out[name][f"{v}|{r}"] = {**c, "right_to_wrong": rw, "wrong_to_right": wr}
    # size-matched control: keep adversary tests, drop as many anchor tests at random as there are adversary tests
    rng = random.Random(0)
    for r in ("R0", "R1"):
        bals = []
        for _ in range(DRAWS):
            p = []
            for i in rows:
                anc = [t["test"] for t in i["tests"] if t["role"] == "anchor"]
                nadv = sum(1 for t in i["tests"] if t["role"] == "adversary")
                drop = set(rng.sample(anc, min(nadv, len(anc))))
                p.append(rules(i, lambda t: t["test"] not in drop)[r])
            bals.append(conf(rows, p)["bal"])
        bals.sort()
        m = sum(bals) / len(bals)
        print(f"{'V2-ctrl size-match':18s} {r:4s} mean bal {m:.3f}  5-95%: {bals[int(.05*DRAWS)]:.3f}-{bals[int(.95*DRAWS)]:.3f}")
        out[name][f"V2-ctrl|{r}"] = {"mean_bal": round(m, 3), "p05": bals[int(.05 * DRAWS)], "p95": bals[int(.95 * DRAWS)]}
    for k in ("implementation", "trace"):
        print(f"{'(ref) ' + k:18s}      " + str(conf(rows, [i['agents'].get(k) == 'drift' for i in rows])))

dst = ROOT / "desa_out/eval/ablation_phase1.json"
dst.write_text(json.dumps(out, indent=1))
print(f"\n-> {dst.relative_to(ROOT)}")
