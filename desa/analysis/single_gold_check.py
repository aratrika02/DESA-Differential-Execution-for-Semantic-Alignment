"""Gold check of the V-single answer keys, for evaluate_rules with desa/config/ablation_single.yaml.
Same judging as desa/key_check.py (judge_test), but on the gold run already made in V-single Phase 2
(1 plain run; the main pipeline's key check used 3). Writes desa_out/ablation_single_loop/<id>/<ts>/gold_check/.
  python desa/analysis/single_gold_check.py [ids_file]
"""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from desa.key_check import judge_test

ids = (ROOT / (sys.argv[1] if len(sys.argv) > 1 else "desa/analysis/sample30_dev.txt")).read_text().split()
ts = time.strftime("%Y%m%d-%H%M%S")
for iid in ids:
    a = ROOT / "desa_out/ablation_single_phase2" / iid
    d = a / (a / "latest.txt").read_text().strip()
    meta = json.loads((d / "focus.json").read_text())
    suite = json.loads((ROOT / meta["suite"]).read_text())
    res = json.loads((d / "gold.json").read_text())
    tests = [judge_test(x, res["inputs"][x["id"]]) for x in suite["inputs"]]
    out = ROOT / "desa_out/ablation_single_loop" / iid / ts / "gold_check"
    out.mkdir(parents=True, exist_ok=True)
    summary = {"instance_id": iid, "suite": meta["suite"], "repeat": 1, "source": str(d.relative_to(ROOT) / "gold.json"),
               "tests_passing_gold": sum(t["verdict"] == "passes_gold" for t in tests), "tests": len(tests),
               "checks_ok": sum(1 for t in tests for c in t.get("checks") or [] if c["verdict"] == "ok"),
               "checks": sum(len(t.get("checks") or []) for t in tests), "results": tests}
    (out / "key_check.json").write_text(json.dumps(summary, indent=1))
    (out.parent.parent / "latest.txt").write_text(ts)
    print(f"{iid}: tests passing gold {summary['tests_passing_gold']}/{summary['tests']}, checks ok {summary['checks_ok']}/{summary['checks']}")
