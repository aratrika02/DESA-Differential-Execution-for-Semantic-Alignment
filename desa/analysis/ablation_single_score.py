"""Score ablation V-single (plan: desa/analysis/ablation_phase1_plan.md).
Arms, all from the same single-call suites and runs:
  S      : every keyed test as generated (no check on buggy)
  S+val  : the loop's validator rules applied to the one buggy run (drops crashing tests and checks that do not
           hold on buggy as stated); 1 buggy run, not 3, so flaky tests are not caught
Rules as in evaluate_rules: A = candidate fails a check; A' = ... in a test gold passes; + regression -> Rule 0 / 1.
Regression results and labels are read unchanged from the saved final evaluations.
  python desa/analysis/ablation_single_score.py            # score the single-call suites
  python desa/analysis/ablation_single_score.py --check-full   # sanity: same code on the full pipeline's suites
"""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from desa.key_check import judge_test
from desa.validity import judge as judge_valid

EVALS = {"dev48": "desa_out/eval/20261213-215348", "eval30": "desa_out/eval/20261214-010713",
         "dev-sample30": "desa_out/eval/20261213-215348"}
SAMPLE = set((ROOT / "desa/analysis/sample30_dev.txt").read_text().split())


def score(suite, runs, use_val):
    tests = [x for x in suite["inputs"] if x.get("expectations")]
    stats = {"keyed": len(tests), "dropped_tests": 0, "checks": 0, "checks_invalid": 0}
    A = Ap = False
    for x in tests:
        rb, rg, rc = (runs[v]["inputs"].get(x["id"]) if runs.get(v) and runs[v].get("inputs") else None
                      for v in ("buggy", "gold", "candidate"))
        if not rg or not rc:
            continue
        x = dict(x)
        stats["checks"] += len(x["expectations"])
        if use_val:
            vb = judge_valid(x, rb) if rb else {"kept": False}
            valid = {e["id"] for e in vb.get("expectations") or [] if e["valid"]}
            stats["checks_invalid"] += len(x["expectations"]) - len(valid)
            if not vb.get("kept") or not valid:
                stats["dropped_tests"] += 1
                continue
            x["expectations"] = [e for e in x["expectations"] if e["id"] in valid]
        kc = judge_test(x, {"runs": rc["runs"]})
        failed = [c for c in kc.get("checks", []) if c["verdict"] != "ok"]      # crashes have no checks: not counted
        if failed:
            A = True
            if judge_test(x, {"runs": rg["runs"]})["verdict"] == "passes_gold":
                Ap = True
    return A, Ap, stats


def conf(rows, key):
    c = dict(TP=0, FP=0, FN=0, TN=0)
    for r in rows:
        p = r[key]
        c[("T" if p == r["y"] else "F") + ("P" if p else "N")] += 1
    c["bal"] = round((c["TP"] / (c["TP"] + c["FN"]) + c["TN"] / (c["TN"] + c["FP"])) / 2, 3)
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-full", action="store_true")
    a = ap.parse_args()
    out = {}
    for name, ev in EVALS.items():
        rows, missing = [], []
        for i in json.loads((ROOT / ev / "rules.json").read_text())["instances"]:
            iid, reg = i["instance_id"], i["regression"] == "yes"
            if name == "dev-sample30" and iid not in SAMPLE:
                continue
            if a.check_full:
                meta = json.loads((ROOT / i["phase2"] / "focus.json").read_text())
                suite = json.loads((ROOT / meta["suite"]).read_text())
                runs = {v: json.loads((ROOT / i["phase2"] / f"{v}.json").read_text()) for v in ("buggy", "gold", "candidate")}
            else:
                d = ROOT / "desa_out/ablation_single" / iid
                if not all((d / "runs" / f"{v}.json").exists() for v in ("buggy", "gold", "candidate")):
                    missing.append(iid)
                    continue
                suite = json.loads((d / "suite.json").read_text())
                runs = {v: json.loads((d / "runs" / f"{v}.json").read_text()) for v in ("buggy", "gold", "candidate")}
            r = {"id": iid, "y": bool(i["y"])}
            for arm, use_val in (("S", False), ("S+val", True)):
                A, Ap, st = score(suite, runs, use_val)
                r[arm + "|R0"], r[arm + "|R1"], r[arm + "|stats"] = A or reg, Ap or reg, st
                r[arm + "|A"] = A
            if a.check_full:
                r["saved_A"] = bool(i["rules"]["A"])
            rows.append(r)
        print(f"\n=== {name}: {len(rows)} scored" + (f", missing {len(missing)}: {missing}" if missing else ""))
        if not rows:
            continue
        if a.check_full:
            mism = [r["id"] for r in rows if r["S+val|A"] != r["saved_A"]]
            print("sanity (full suites, S+val Rule A vs saved Rule A): mismatches", mism)
        for arm in ("S", "S+val"):
            st = [r[arm + "|stats"] for r in rows]
            ck, inv = sum(s["checks"] for s in st), sum(s["checks_invalid"] for s in st)
            print(f"{arm:6s} keyed tests/instance {sum(s['keyed'] for s in st)/len(st):.1f}"
                  + (f", tests dropped on buggy {sum(s['dropped_tests'] for s in st)}/{sum(s['keyed'] for s in st)}, "
                     f"checks invalid on buggy {inv}/{ck}" if arm == "S+val" else ""))
            for rule in ("R0", "R1"):
                c = conf(rows, f"{arm}|{rule}")
                print(f"   {rule}: TP {c['TP']:2d} FP {c['FP']:2d} FN {c['FN']:2d} TN {c['TN']:2d}  bal {c['bal']:.3f}")
                out.setdefault(name, {})[f"{arm}|{rule}"] = c
    if not a.check_full:
        (ROOT / "desa_out/eval/ablation_single.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
