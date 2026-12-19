"""Run the gate on the instances and injections named in a config; write receipts, a trace and compute.json.

    python -m src.run --config config/smoke.yaml --device cpu

Replay only: reads the stored inputs in experiments/inputs/; makes no LLM or network call. Every instance and
every injection runs on a fresh temporary copy of that instance's files, so experiments/inputs/ is never changed.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import resource
import shutil
import sys
import tempfile
import time
from pathlib import Path

from src.calibration import calibration
from src.common import ROLES, SCHEMA_VERSION, read_json, read_labels, rel, resolve, sha256_file, write_json, load_config
from src.course_receipt import build as build_course_receipt, run_key
from src.inject import INJECTIONS, REPAIRABLE, apply
from src.pipeline import UNWARRANTED_CLAIMS, run_instance


def _peak_rss_mb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / (1024 * 1024) if sys.platform == "darwin" else r / 1024, 1)


def _workspace(inputs: Path, iid: str, expected: dict, tmp: Path) -> tuple[Path, Path]:
    inst, store = tmp / iid, tmp / "store"
    shutil.copytree(inputs / iid, inst)
    store.mkdir()
    for e in expected.values():
        shutil.copyfile(inputs / "store" / e["sha256"], store / e["sha256"])
    return inst, store


def _injection_outcome(inj: dict, rec: dict, baseline_action: str) -> dict:
    if not inj["applicable"]:
        return {"detected": None, "correct": None, "baseline_action": baseline_action}
    found = {p["role"] for p in rec["repair"]["problems_found"]}
    if inj["name"] == "injected_regression":
        detected = rec["checker2"].get("invariant", {}).get("holds") is False
        correct = rec["action"] == "handoff" and detected
    elif inj["name"] in REPAIRABLE:
        detected = inj["role"] in found
        correct = detected and rec["repair"]["resolved"] and rec["action"] == baseline_action
    else:
        detected = inj["role"] in found
        correct = detected and rec["action"] == "defer"
    return {"detected": detected, "correct": correct, "baseline_action": baseline_action}


def execute(cfg: dict) -> dict:
    if cfg.get("mode", "replay") != "replay":
        raise SystemExit("only mode: replay is implemented")
    t0, c0 = time.perf_counter(), time.process_time()
    inputs = resolve(cfg["inputs_dir"])
    manifest_path = inputs / "manifest.json"
    manifest = read_json(manifest_path)["instances"]
    ids = sorted(read_labels(inputs)) if cfg["instances"] == "all" else list(cfg["instances"])
    injections = cfg.get("injections") or []
    for inj in injections:
        if inj["name"] not in INJECTIONS:
            raise SystemExit(f"unknown injection {inj['name']}")

    def run_baseline(iid: str) -> dict:
        with tempfile.TemporaryDirectory() as td:
            exp = copy.deepcopy(manifest[iid])
            inst, store = _workspace(inputs, iid, exp, Path(td))
            rec = run_instance(inst, iid, exp, store, cfg)
        return {"run": {"kind": "baseline", "injection": None}, **rec}

    receipts, trace = [], []
    baseline = {}
    for iid in ids:
        rec = run_baseline(iid)
        baseline[iid] = rec["action"]
        receipts.append(rec)

    # calibration is a property of the detector on the whole labelled set, so it always uses all instances
    labels = read_labels(inputs)
    by_id = {r["instance_id"]: r for r in receipts}
    pop = [by_id.get(i) or run_baseline(i) for i in sorted(labels)]
    pop = [r for r in pop if r["checker1"].get("status") == "complete"]
    calib = calibration([r["checker1"]["drift_score"] for r in pop], [labels[r["instance_id"]] for r in pop])
    for inj in injections:
        targets = ids if inj.get("targets", "all") == "all" else list(inj["targets"])
        for iid in targets:
            with tempfile.TemporaryDirectory() as td:
                exp = copy.deepcopy(manifest[iid])
                inst, store = _workspace(inputs, iid, exp, Path(td))
                info = apply(inj["name"], inst, store, exp, iid)
                rec = run_instance(inst, iid, exp, store, cfg)
            info["outcome"] = _injection_outcome(info, rec, baseline.get(iid) or "unknown")
            receipts.append({"run": {"kind": "injection", "injection": info}, **rec})

    for r in receipts:
        inj = r["run"]["injection"]
        trace.append({"instance_id": r["instance_id"], "kind": r["run"]["kind"],
                      "injection": inj["name"] if inj else None, "action": r["action"], "reasons": r["reasons"],
                      "drift_score": r["checker1"].get("drift_score"),
                      "repair_attempts": r["repair"]["attempts"]})

    out = resolve(cfg["output_dir"])
    for r in receipts:
        inj = r["run"]["injection"]
        name = r["instance_id"] + (f"__{inj['name']}" if inj else "")
        write_json(out / "receipts" / f"{name}.json", r)
    out.mkdir(parents=True, exist_ok=True)
    (out / "trace.jsonl").write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in trace), encoding="utf-8")

    base = [r for r in receipts if r["run"]["kind"] == "baseline"]
    injr = [r for r in receipts if r["run"]["kind"] == "injection"]
    combined = {
        "schema_version": SCHEMA_VERSION, "mode": "replay",
        "config": {"path": cfg["_path"], "sha256": cfg["_sha256"]},
        "inputs_manifest": {"path": rel(manifest_path), "sha256": sha256_file(manifest_path)},
        "summary": {
            "instances": len(base),
            "actions": {a: sum(r["action"] == a for r in base) for a in ("admit", "defer", "handoff")},
            "injections": len(injr),
            "injections_not_applicable": sum(not r["run"]["injection"]["applicable"] for r in injr),
            "injections_detected": sum(bool(r["run"]["injection"]["outcome"]["detected"]) for r in injr),
            "injections_correct": sum(bool(r["run"]["injection"]["outcome"]["correct"]) for r in injr),
        },
        "calibration": calib,
        "unwarranted_claims": UNWARRANTED_CLAIMS,
        "receipts": receipts,
    }
    write_json(resolve(cfg["gate_receipt"]), combined)
    manifest_doc = read_json(manifest_path)
    msha = sha256_file(manifest_path)
    versions = {"gate_receipt_schema": SCHEMA_VERSION, "config": cfg["_path"], "config_sha256": cfg["_sha256"],
                "inputs_manifest_sha256": msha,
                "detector": "Experiment 4b spec grading, DeepSeek V4.1 Flash grades (prompt grade-v3), replayed",
                "python": platform.python_version()}
    course_paths = []
    for r in receipts:
        cp = out / "course_receipts" / f"{run_key(r)}.json"
        write_json(cp, build_course_receipt([r], cfg, manifest_doc, msha, calib, UNWARRANTED_CLAIMS, versions))
        course_paths.append(rel(cp))
    course = None
    if cfg.get("receipt"):
        course = build_course_receipt(receipts, cfg, manifest_doc, msha, calib, UNWARRANTED_CLAIMS, versions)
        write_json(resolve(cfg["receipt"]), course)

    compute = {"config": cfg["_path"], "device": "cpu", "runs": len(receipts),
               "wall_seconds": round(time.perf_counter() - t0, 2), "cpu_seconds": round(time.process_time() - c0, 2),
               "peak_rss_mb": _peak_rss_mb(), "cpu_count": os.cpu_count(), "platform": platform.platform(),
               "python": platform.python_version(), "gpu": None, "llm_calls": 0, "network_calls": 0}
    write_json(resolve(cfg["compute"]), compute)
    return {"receipt": combined, "course_receipt": course, "course_receipts": course_paths, "compute": compute}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--device", default="cpu", choices=["cpu"])
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    res = execute(cfg)
    s = res["receipt"]["summary"]
    print(f"instances {s['instances']}: {s['actions']}; injections {s['injections']}: "
          f"detected {s['injections_detected']}, correct {s['injections_correct']}")
    c = res["compute"]
    print(f"wall {c['wall_seconds']} s, cpu {c['cpu_seconds']} s, peak RSS {c['peak_rss_mb']} MB")
    cal = res["receipt"]["calibration"]
    print(f"calibration on {cal['n']} instances: ECE {cal['ece']}, Brier {cal['brier']}, NLL {cal['nll']}")
    if cfg.get("replay_smoke"):
        rs = run_smoke_replay(cfg)
        print(f"replay smoke: {rs['status']}; DESA {rs['desa_instances']} instances, "
              f"{rs['desa_mismatches_vs_saved']} differences from the saved verdicts; Exp 4b grader re-run from "
              f"cache identical on {rs['grader_replay']['identical']}/{rs['grader_replay']['instances']}")
        if rs["status"] != "pass":
            raise SystemExit("replay smoke failed")


def finish_compute(cfg: dict, part: str, seconds: float, extra: dict | None = None) -> dict:
    """Add a replay part to the compute record written by execute(): its time, and the process's peak memory."""
    path = resolve(cfg["compute"])
    c = read_json(path)
    c.setdefault("parts", {"gate": {"wall_seconds": c["wall_seconds"], "cpu_seconds": c["cpu_seconds"]}})
    c["parts"][part] = {"wall_seconds": seconds, **(extra or {})}
    c["wall_seconds"] = round(sum(v["wall_seconds"] for v in c["parts"].values()), 2)
    c["cpu_seconds"] = round(time.process_time(), 2)
    c["peak_rss_mb"] = _peak_rss_mb()
    c["research_api_usage"] = {
        "used_by_this_run": False,
        "note": ("The research runs that produced the stored outputs (LLM calls through OpenRouter, Modal sandboxes) "
                 "are optional scale-up and are not needed here: this run replays their stored outputs on CPU. "
                 "Per-call usage is logged next to each stored output (usage / llm_totals fields); "
                 "the total spend is not recomputed from them: report it from the OpenRouter and Modal billing records "
                 "(REPRODUCIBILITY.md, section 'Optional API usage').")}
    write_json(path, c)
    return c


def run_smoke_replay(cfg: dict) -> dict:
    from src.replay import smoke
    rs = smoke.run(cfg)
    out = resolve(cfg["output_dir"])
    write_json(out / "replay_smoke.json", rs)
    with open(out / "trace.jsonl", "a", encoding="utf-8") as f:
        for v in rs["desa_verdicts"]:
            f.write(json.dumps({"kind": "desa_replay", **v}, ensure_ascii=False) + "\n")
        f.write(json.dumps({"kind": "grader_replay", **rs["grader_replay"]}, ensure_ascii=False) + "\n")
    finish_compute(cfg, "replay_smoke", rs["seconds"], {"status": rs["status"]})
    return rs


if __name__ == "__main__":
    main()
