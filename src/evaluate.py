"""Run the gate (src.run.execute) and report task performance and policy behaviour separately.

    python -m src.evaluate --config config/cpu.yaml --device cpu

Task (detection, baseline runs, instances where Checker 1 is complete): AUROC of the drift score against the
label y (1 = drift), and TP / FP / FN / TN, precision, recall, specificity, MCC at thresholds.drift_score.
Policy (gate actions on baseline runs), under two definitions of "should be admitted", both reported:
  main_label                  y = 0 (report labels: Astra, with the owner's override for pydata__xarray-6938; main count)
  second_label_and_tests      y = 0 and the patch resolves its SWE-bench tests (second count)
  false_admission_rate   admitted but should not be / all that should not be
  false_rejection_rate   deferred or handed off but should be admitted / all that should be
Checker coverage, failure detection and repair success come from the injection runs; runtime and peak memory
from compute.json.
"""
from __future__ import annotations

import argparse
import math

from src.common import read_json, read_labels, rel, resolve, write_json, load_config
from utilities.verification.validate import validate_receipt
from src.run import execute


def auroc(scores: list[float], y: list[int]) -> float | None:
    pos = [s for s, t in zip(scores, y) if t == 1]
    neg = [s for s, t in zip(scores, y) if t == 0]
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 4)


def confusion(pred: list[int], y: list[int]) -> dict:
    tp = sum(p and t for p, t in zip(pred, y)); fp = sum(p and not t for p, t in zip(pred, y))
    fn = sum((not p) and t for p, t in zip(pred, y)); tn = sum((not p) and (not t) for p, t in zip(pred, y))
    div = lambda a, b: round(a / b, 4) if b else None
    den = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {"TP": tp, "FP": fp, "FN": fn, "TN": tn, "precision": div(tp, tp + fp), "recall": div(tp, tp + fn),
            "specificity": div(tn, tn + fp), "mcc": round((tp * tn - fp * fn) / den, 4) if den else None}


def metrics(res: dict, cfg: dict) -> dict:
    labels = read_labels(resolve(cfg["inputs_dir"]))
    recs = res["receipt"]["receipts"]
    base = [r for r in recs if r["run"]["kind"] == "baseline"]
    injr = [r for r in recs if r["run"]["kind"] == "injection"]
    t = cfg["thresholds"]["drift_score"]

    scored = [r for r in base if r["checker1"].get("status") == "complete"]
    s = [r["checker1"]["drift_score"] for r in scored]
    y = [labels[r["instance_id"]] for r in scored]
    task = {"instances_scored": len(scored), "auroc": auroc(s, y), "threshold": t,
            "at_threshold": confusion([int(v >= t) for v in s], y)}

    policy = {"actions": {a: sum(r["action"] == a for r in base) for a in ("admit", "defer", "handoff")}}
    for name in ("main_label", "second_label_and_tests"):
        should = {}
        for r in base:
            ok = labels[r["instance_id"]] == 0
            if name == "second_label_and_tests":
                ok = ok and bool(r["checker2"].get("report", {}).get("resolved"))
            should[r["instance_id"]] = ok
        adm = {r["instance_id"]: r["action"] == "admit" for r in base}
        n_should = sum(should.values()); n_not = len(base) - n_should
        fa = [i for i in adm if adm[i] and not should[i]]
        fr = [i for i in adm if not adm[i] and should[i]]
        policy[name] = {"should_admit": n_should, "should_not_admit": n_not,
                        "false_admissions": fa, "false_admission_rate": round(len(fa) / n_not, 4) if n_not else None,
                        "false_rejections": fr, "false_rejection_rate": round(len(fr) / n_should, 4) if n_should else None}

    claims = [c for r in base for c in r["claims"]]
    coverage = {"checker1_complete": sum(r["checker1"].get("status") == "complete" for r in base),
                "checker2_complete": sum(r["checker2"].get("status") == "complete" for r in base),
                "both_complete": sum(r["checker1"].get("status") == "complete" and r["checker2"].get("status") == "complete" for r in base),
                "instances": len(base), "claims": len(claims),
                "claims_with_verdict": sum(c["check"]["verdict"] in ("pass", "fail") for c in claims),
                "claims_by_tier": {tt: sum(c["risk_tier"] == tt for c in claims) for tt in ("high", "medium", "low")}}

    na = [r for r in injr if not r["run"]["injection"]["applicable"]]
    injr = [r for r in injr if r["run"]["injection"]["applicable"]]
    by = {}
    for r in injr:
        inj = r["run"]["injection"]
        b = by.setdefault(inj["name"], {"runs": 0, "detected": 0, "correct": 0, "actions": {}})
        b["runs"] += 1; b["detected"] += inj["outcome"]["detected"]; b["correct"] += inj["outcome"]["correct"]
        b["actions"][r["action"]] = b["actions"].get(r["action"], 0) + 1
    rep = [r for r in injr if r["run"]["injection"]["name"] in ("missing_file", "corrupted_file", "hash_tamper")]
    failures = {"runs": len(injr), "not_applicable": len(na), "detected": sum(r["run"]["injection"]["outcome"]["detected"] for r in injr),
                "correct": sum(r["run"]["injection"]["outcome"]["correct"] for r in injr),
                "repair_attempted": sum(r["repair"]["attempts"] > 0 for r in injr),
                "repair_success": sum(r["repair"]["resolved"] for r in rep), "repairable_runs": len(rep),
                "by_injection": by}
    task["calibration"] = res["receipt"]["calibration"]
    invalid = {p: e for p in res["course_receipts"] if (e := validate_receipt(read_json(resolve(p)), strict=True))}
    course = {"receipts": len(res["course_receipts"]), "valid_strict": len(res["course_receipts"]) - len(invalid),
              "invalid": invalid, "location": rel(cfg["output_dir"]) + "/course_receipts/"}
    return {"config": cfg["_path"], "task": task, "policy": policy, "checker_coverage": coverage,
            "failure_injection": failures, "course_receipts": course, "compute": res["compute"]}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--device", default="cpu", choices=["cpu"])
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    m = metrics(execute(cfg), cfg)
    write_json(resolve(cfg["metrics"]), m)
    rep = report_replay(cfg, m) if cfg.get("report_replay") else None
    t, p, c, f = m["task"], m["policy"], m["checker_coverage"], m["failure_injection"]
    print(f"task: AUROC {t['auroc']} on {t['instances_scored']}; at t={t['threshold']}: {t['at_threshold']}")
    cal = t["calibration"]
    print(f"calibration: ECE {cal['ece']} ({cal['bins']} bins), Brier {cal['brier']}, NLL {cal['nll']}")
    print(f"policy actions {p['actions']}")
    for n in ("main_label", "second_label_and_tests"):
        print(f"  {n}: false admission {p[n]['false_admission_rate']} {p[n]['false_admissions']}; "
              f"false rejection {p[n]['false_rejection_rate']} {p[n]['false_rejections']}")
    print(f"coverage: both checkers complete {c['both_complete']}/{c['instances']}; claims {c['claims']} {c['claims_by_tier']}")
    print(f"injections: {f['runs']} applicable runs ({f['not_applicable']} not applicable), detected {f['detected']}, correct {f['correct']}, "
          f"repair success {f['repair_success']}/{f['repairable_runs']}")
    cr = m["course_receipts"]
    print(f"course receipts: {cr['valid_strict']}/{cr['receipts']} valid (strict, course validator) in {cr['location']}")
    if rep:
        print(f"report replay: {rep['counts']} (checks against config/report_expected.yaml; "
              f"details in {cfg['report_replay']['checks']})")
        for c in rep["table"]:
            if c["status"] != "match":
                print(f"  {c['status']}: [{c['section']}] {c['claim']} -> {c['value']}")
        c = rep["compute"]
        print(f"compute (gate + report replay): {c['wall_seconds']} s wall, {c['peak_rss_mb']} MB peak")
        if rep["counts"]["differs"] or rep["counts"]["missing"]:
            raise SystemExit("report replay: some numbers differ from the report")
    else:
        print(f"compute: {m['compute']['wall_seconds']} s wall, {m['compute']['peak_rss_mb']} MB peak")


def report_replay(cfg: dict, gate_metrics: dict) -> dict:
    """Recompute every number in the report from the stored outputs and compare (src/replay/report.py)."""
    import json as _json
    from src.replay import manifest, report
    from src.run import finish_compute
    mv = manifest.verify()        # fail closed: no number is recomputed from missing or altered stored outputs
    if not mv["ok"]:
        raise SystemExit(f"report replay deferred: {len(mv['missing'])} stored files missing, {len(mv['changed'])} "
                         f"changed against {manifest.MANIFEST} (e.g. {(mv['missing'] + mv['changed'])[:3]})")
    res = report.compute(gate_metrics=gate_metrics)
    res["artifacts_manifest"] = {k: mv[k] for k in ("files", "ok")}
    table = report.checks(res)
    counts = report.write(res, table, cfg)
    trace = resolve(cfg["output_dir"]) / "trace.jsonl"
    with open(trace, "a", encoding="utf-8") as f:
        for c in table:
            f.write(_json.dumps({"kind": "report_check", "id": c["id"], "status": c["status"],
                                 "value": c.get("value")}, ensure_ascii=False, default=str) + "\n")
    comp = finish_compute(cfg, "report_replay", res["_timing_seconds"]["total"],
                          {"steps": res["_timing_seconds"], "checks": counts})
    return {"counts": counts, "table": table, "compute": comp}


if __name__ == "__main__":
    main()
