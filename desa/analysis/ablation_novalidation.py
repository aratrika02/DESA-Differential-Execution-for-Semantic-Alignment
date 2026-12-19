"""V-noval: the Full pipeline's tests with their ORIGINAL answer keys (as the writer produced them, before the
validator dropped checks that did not hold on buggy), scored on the saved Phase 2 runs. Free (no runs, no LLM).
Limit: the few tests the validator dropped whole were never run in Phase 2, so they cannot be scored (counted).
  python desa/analysis/ablation_novalidation.py
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from desa.key_check import judge_test
from fault_localization.parsing import extract_json

EVALS = {"dev48": ("desa_out/eval/20261213-215348", None), "eval30": ("desa_out/eval/20261214-010713", None),
         "dev-sample30": ("desa_out/eval/20261213-215348", set((ROOT / "desa/analysis/sample30_dev.txt").read_text().split()))}


def original_keys(iid):
    d = ROOT / "desa_out/loop" / iid
    log = json.loads((d / (d / "latest.txt").read_text().strip() / "log.json").read_text())
    keys = {}
    for e in log:
        if e["step"] not in ("anchor", "adversary") or not e.get("raw_text"):
            continue
        try:
            raw = extract_json(e["raw_text"])
        except ValueError:
            continue
        tests = raw.get("tests") if isinstance(raw, dict) and "tests" in raw else [raw.get("test", raw)] if isinstance(raw, dict) else []
        for t in tests:
            if not isinstance(t, dict):
                continue
            tid = e.get("id") if e["step"] == "adversary" else t.get("id")
            if tid and t.get("expectations"):
                keys[tid] = t["expectations"]
    return keys


def conf(rows, k):
    c = dict(TP=0, FP=0, FN=0, TN=0)
    for r in rows:
        p = r[k]; c[("T" if p == r["y"] else "F") + ("P" if p else "N")] += 1
    c["bal"] = round((c["TP"] / (c["TP"] + c["FN"]) + c["TN"] / (c["TN"] + c["FP"])) / 2, 3)
    return c


for name, (ev, only) in EVALS.items():
    rows, extra_checks, unmatched = [], 0, 0
    for i in json.loads((ROOT / ev / "rules.json").read_text())["instances"]:
        iid = i["instance_id"]
        if i.get("status") != "ok" or (only and iid not in only):
            continue
        p2 = ROOT / i["phase2"]
        suite = json.loads((ROOT / json.loads((p2 / "focus.json").read_text())["suite"]).read_text())
        runs = {v: json.loads((p2 / f"{v}.json").read_text()) for v in ("gold", "candidate")}
        orig = original_keys(iid)
        A = Ap = False
        for x in suite["inputs"]:
            if not x.get("expectations"):
                continue
            exps = orig.get(x["id"])
            if not exps:
                unmatched += 1; exps = x["expectations"]
            extra_checks += len(exps) - len(x["expectations"])
            y = dict(x, expectations=exps)
            rc, rg = runs["candidate"]["inputs"].get(x["id"]), runs["gold"]["inputs"].get(x["id"])
            if not rc or not rg:
                continue
            kc = judge_test(y, {"runs": rc["runs"]})
            if any(c["verdict"] != "ok" for c in kc.get("checks", [])):
                A = True
                if judge_test(y, {"runs": rg["runs"]})["verdict"] == "passes_gold":
                    Ap = True
        reg = i["regression"] == "yes"
        rows.append({"id": iid.split("__")[1], "y": bool(i["y"]), "R0": A or reg, "R1": Ap or reg,
                     "F0": bool(i["rules"]["A2"]), "F1": bool(i["rules"]["A'+A2"])})
    print(f"\n=== {name}: {len(rows)} instances | checks put back: {extra_checks} | tests without original key found: {unmatched}")
    for lab, k, f in (("Rule 0", "R0", "F0"), ("Rule 1", "R1", "F1")):
        c, cf = conf(rows, k), conf(rows, f)
        flips = [(r["id"], "drift" if r["y"] else "aligned", "full" if r[f] else "-", "noval" if r[k] else "-") for r in rows if r[k] != r[f]]
        print(f"  {lab}: Full {cf['bal']:.3f} ({cf['TP']}/{cf['FP']}/{cf['FN']}/{cf['TN']})  no validation {c['bal']:.3f} ({c['TP']}/{c['FP']}/{c['FN']}/{c['TN']})  changes: {flips}")
