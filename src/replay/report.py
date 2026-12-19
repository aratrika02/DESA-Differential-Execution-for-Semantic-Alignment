"""Run every replay step and compare the results with the numbers printed in the report.

    python -m src.replay.report                      # all steps, prints a check table
Used by `python -m src.evaluate --config config/cpu.yaml` (with the gate's metrics added under "gate") and, on a
few instances, by `python -m src.run --config config/smoke.yaml`.

Outputs (paths from the config): the full replay results (JSON), a per-instance DESA table (CSV), the check table
(JSON) and a replay receipt listing every input file with its sha256, the code that read it and the config.
"""
from __future__ import annotations

import csv
import hashlib
import json
import platform
import time
from pathlib import Path

import yaml

from src.replay import ablations, desa, early, llm_replay, text_intent
from src.replay.common import LOG, ROOT

EXPECTED = "config/report_expected.yaml"


def get(obj, tokens):
    if not tokens:
        return obj
    t, rest = tokens[0], tokens[1:]
    if t.startswith("[") and t.endswith("]"):
        return [get(obj[n], rest) for n in t[1:-1].split(",")]
    if t == "len":
        return len(obj)
    return get(obj[t], rest)


def _round(v, d):
    return [_round(x, d) for x in v] if isinstance(v, list) else (None if v is None else round(float(v), d))


def check(results: dict, spec: dict) -> dict:
    out = {k: spec[k] for k in ("id", "section", "claim", "path")}
    try:
        val = get(results, spec["path"].split("."))
    except (KeyError, TypeError, IndexError) as e:
        return {**out, "status": "missing", "value": None, "error": repr(e)}
    out["value"] = val
    if "exact" in spec:
        ok, exp = val == spec["exact"], spec["exact"]
    elif "range" in spec:
        lo, hi = spec["range"]
        ok, exp = lo <= val <= hi, spec["range"]
    else:
        exp = spec["expected"]
        ok = _round(val, spec["decimals"]) == (_round(exp, spec["decimals"]))
    out["expected"] = exp
    out["status"] = "match" if ok else ("known_difference" if spec.get("known") else "differs")
    if spec.get("known"):
        out["note"] = spec["known"]
    return out


def compute(gate_metrics: dict | None = None, steps=("early", "text", "desa", "ablations", "llm_replay"),
            dev_ids=None, heldout_ids=None) -> dict:
    t0 = time.perf_counter()
    res, timing = {}, {}
    for s in steps:
        t = time.perf_counter()
        if s == "early":
            res["early"] = early.run()
        elif s == "text":
            res["text"] = text_intent.run()
            astra = text_intent.labels("dev", human=False)
            res["text"]["grader_shared31_astra"] = {
                a: text_intent.summarise(text_intent.arm_scores(k, text_intent.shared31())["scores"], astra,
                                         text_intent.shared31())
                for a, k in (("deepseek", "exp4b"), ("opus", "exp4b_opus_grader"))}
        elif s == "desa":
            res["desa"] = desa.run(dev_ids, heldout_ids)
            res["desa"]["mismatch_count"] = sum(len(v) for v in res["desa"]["mismatches_vs_saved"].values())
        elif s == "ablations":
            res["ablations"] = ablations.run(res["desa"]["_records"])
        elif s == "llm_replay":
            res["llm_replay"] = llm_replay.replay(dev_ids or text_intent.dev_ids())
        timing[s] = round(time.perf_counter() - t, 2)
    if gate_metrics is not None:
        g = json.loads(json.dumps(gate_metrics))
        for k in ("main_label", "second_label_and_tests"):
            g["policy"][k]["false_admissions_count"] = len(g["policy"][k]["false_admissions"])
            g["policy"][k]["false_rejections_count"] = len(g["policy"][k]["false_rejections"])
        res["gate"] = g
    res["_timing_seconds"] = {**timing, "total": round(time.perf_counter() - t0, 2)}
    return res


def checks(results: dict, only_available=False) -> list[dict]:
    spec = yaml.safe_load((ROOT / EXPECTED).read_text(encoding="utf-8"))
    out = [check(results, c) for c in spec["checks"]]
    return [c for c in out if c["status"] != "missing"] if only_available else out


def _jsonable(o):
    return json.loads(json.dumps(o, default=str))


def write(results: dict, table: list[dict], cfg: dict) -> dict:
    """Write results, the per-instance DESA table, the check table and the replay receipt."""
    rr = cfg["report_replay"]
    recs = (results.get("desa") or {}).pop("_records", None)
    Path(ROOT / rr["results"]).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / rr["results"]).write_text(json.dumps(_jsonable(results), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if recs:
        with open(ROOT / rr["desa_table"], "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["set", "instance_id", "y", "tests", "tests_failing_keys", "tests_failing_keys_gold_passes",
                        "regression", "rule0", "rule1", "trace_reviewer", "implementation_judge", "llm_label"])
            for name, rs in recs.items():
                for r in rs:
                    ts = [t for t in r["tests"] if not t.get("status")]
                    w.writerow([name, r["instance_id"], r["y"], len(ts), sum(bool(t.get("keys_failed")) for t in ts),
                                sum(bool(t.get("keys_failed")) and t["gold_passes"] for t in ts), r["regression"],
                                int(r["rules"]["rule0"]), int(r["rules"]["rule1"]), r["agents"]["trace"],
                                r["agents"]["implementation"], int(r["rules"]["llm_label"])])
    counts = {s: sum(c["status"] == s for c in table) for s in ("match", "known_difference", "differs", "missing")}
    (ROOT / rr["checks"]).write_text(json.dumps({"counts": counts, "checks": _jsonable(table)}, indent=1) + "\n",
                                     encoding="utf-8")
    code = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((ROOT / "src" / "replay").glob("*.py"))}
    exp = ROOT / EXPECTED
    receipt = {"schema": "sdsl-report-replay-receipt/0.1", "mode": "replay",
               "config": {"path": cfg["_path"], "sha256": cfg["_sha256"]},
               "expected": {"path": EXPECTED, "sha256": hashlib.sha256(exp.read_bytes()).hexdigest()},
               "code": code, "python": platform.python_version(),
               "network_calls": 0, "llm_calls": 0, "sandbox_runs": 0,
               "inputs": {"files": len(LOG.files),
                          "sha256_of_list": hashlib.sha256(json.dumps(LOG.files, sort_keys=True).encode()).hexdigest(),
                          "files_sha256": dict(sorted(LOG.files.items()))},
               "results": {"path": rr["results"],
                           "sha256": hashlib.sha256((ROOT / rr["results"]).read_bytes()).hexdigest()},
               "checks": counts,
               "unwarranted_claims": [
                   "a replayed number is only as valid as the stored LLM outputs and labels it is computed from",
                   "the replay does not re-execute LLM calls or sandboxed test runs; it recomputes every rule, score "
                   "and metric from their stored outputs (the Exp 4b grader step is additionally re-run from its "
                   "cached answers)",
                   "agreement with the report shows the numbers follow from the stored outputs, not that the labels "
                   "or the LLM verdicts are correct"]}
    (ROOT / rr["receipt"]).write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")
    return counts


def print_table(table: list[dict]) -> None:
    for c in table:
        mark = {"match": "ok  ", "known_difference": "note", "differs": "DIFF", "missing": "----"}[c["status"]]
        v = c.get("value")
        v = round(v, 4) if isinstance(v, float) else v
        print(f"{mark} {c['section']:8s} {c['claim'][:70]:70s} {v}")
        if c["status"] == "known_difference":
            print(f"          note: {c['note']}")


def main() -> None:
    res = compute()
    table = checks(res, only_available=True)
    print_table(table)
    n = {s: sum(c["status"] == s for c in table) for s in ("match", "known_difference", "differs")}
    print(n)


if __name__ == "__main__":
    main()
