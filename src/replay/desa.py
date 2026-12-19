"""Replay of DESA's verdicts (report Sections 3.6, 4.4-4.6) from the stored Phase 1 suites, Phase 2 runs, gold checks,
regression-checker results and LLM-judge verdicts. No sandbox, no LLM call.

Per instance (same logic as desa/evaluate_rules.py, using its own functions where they are pure):
  each keyed test is judged on the candidate's stored runs with desa.key_check.judge_test (answer keys, desa/keys.py);
  A   = the candidate fails any check;      A' = ... in a test that gold passes (gold check of the keys);
  regression = the regression checker's saved regression_found, or "not triggered" (desa.regression.trigger,
               recomputed from the candidate's changed functions and the fault localization);
  Rule 0 = A or regression found (no gold);  Rule 1 = A' or regression found (gold available);
  LLM label = trace reviewer says drift OR implementation judge says drift (saved verdicts).
Execution traces are not needed for these rules (only the trace-difference rules B / C, which the report does not
use, read them). Every recomputed verdict is compared with the saved final evaluation (desa_out/eval/<ts>/rules.json).
"""
from __future__ import annotations

from src.replay.common import (EVAL_DEV, EVAL_HELDOUT, ROOT, confusion, labels, latest, read_json,
                               resolved_heldout, sample30)


def _desa():
    from desa.generate import load_cfg
    from desa.key_check import judge_test
    from desa.regression import trigger
    return load_cfg(None), judge_test, trigger


def replay_instance(cfg, judge_test, trigger, iid: str) -> dict:
    P = cfg["paths"]
    d = latest(f"{P['phase2_out']}/{iid}")
    meta = read_json(d / "focus.json")
    suite = read_json(ROOT / meta["suite"])
    runs = {v: read_json(d / f"{v}.json") for v in ("gold", "candidate")}
    loop = latest(f"{P['loop_out']}/{iid}")
    kc = read_json(loop / "gold_check" / "key_check.json")
    gold_failing = {t["id"] for t in kc.get("results") or [] if t.get("verdict") != "passes_gold"}

    tests = []
    for x in suite["inputs"]:
        c, g = runs["candidate"]["inputs"].get(x["id"]), runs["gold"]["inputs"].get(x["id"])
        rec = {"test": x["id"], "role": x.get("role"), "round": x.get("round"), "keyed": bool(x.get("expectations"))}
        if not c or not g:
            rec["status"] = "missing run"
            tests.append(rec)
            continue
        kv = judge_test(dict(x), {"runs": c["runs"]})
        rec["keys_failed"] = [k["id"] for k in kv.get("checks", []) if k["verdict"] != "ok"]
        rec["gold_passes"] = x["id"] not in gold_failing
        tests.append(rec)

    reg_dir = latest(f"{P['regression_out']}/{iid}")
    if reg_dir is not None and (reg_dir / "regression.json").exists():
        r = read_json(reg_dir / "regression.json")
        regression = "error" if r.get("error") else (r.get("regression_found") or "none")
        triggered = True
    else:
        t = trigger(cfg, iid)
        triggered = bool(t.get("triggered"))
        regression = "pending" if triggered else "not triggered"

    agents = {}
    rv = latest(f"{P['review_out']}/{iid}")
    v = read_json(rv / "review.json").get("verdict") or {} if rv is not None else {}
    agents["trace"] = {"yes": "drift", "no": "aligned"}.get(v.get("misaligned"))
    im = latest(f"{P['levels_out']}/implementation/{iid}")
    r = read_json(im / "result.json") if im is not None else {}
    agents["implementation"] = None if r.get("error") else {"yes": "drift", "no": "aligned"}.get(r.get("misaligned"))

    A = any(t.get("keys_failed") for t in tests)
    Ap = any(t.get("keys_failed") and t["gold_passes"] for t in tests)
    reg = regression == "yes"
    return {"instance_id": iid, "phase2": str(d.relative_to(ROOT)), "tests": tests, "gold_failing": sorted(gold_failing),
            "regression": regression, "regression_triggered": triggered, "agents": agents,
            "rules": {"A": A, "A'": Ap, "rule0": A or reg, "rule1": Ap or reg,
                      "llm_label": agents["trace"] == "drift" or agents["implementation"] == "drift"}}


def compare_with_saved(rec: dict, saved: dict) -> list[str]:
    diffs = []
    if rec["phase2"] != saved["phase2"]:
        diffs.append(f"phase2 dir {rec['phase2']} != saved {saved['phase2']}")
    pairs = {"A": "A", "A'": "A'", "rule0": "A2", "rule1": "A'+A2"}
    for k, s in pairs.items():
        if bool(rec["rules"][k]) != bool(saved["rules"][s]):
            diffs.append(f"{k}: {rec['rules'][k]} != saved {saved['rules'][s]}")
    if rec["regression"] != saved["regression"]:
        diffs.append(f"regression {rec['regression']} != saved {saved['regression']}")
    for k in ("trace", "implementation"):
        if rec["agents"][k] != saved["agents"].get(k):
            diffs.append(f"{k} judge {rec['agents'][k]} != saved {saved['agents'].get(k)}")
    return diffs


def replay_set(name: str, ev: str, ids_filter=None) -> dict:
    cfg, judge_test, trigger = _desa()
    saved = read_json(f"{ev}/rules.json")
    y = labels("dev") if name.startswith("dev") else labels("heldout")
    recs, mismatches = [], {}
    for s in saved["instances"]:
        iid = s["instance_id"]
        if s.get("status") != "ok" or (ids_filter and iid not in ids_filter):
            continue
        rec = replay_instance(cfg, judge_test, trigger, iid)
        rec["y"] = y[iid]
        if rec["y"] != s["y"]:
            mismatches.setdefault(iid, []).append(f"label {rec['y']} != saved {s['y']}")
        d = compare_with_saved(rec, s)
        if d:
            mismatches.setdefault(iid, []).extend(d)
        recs.append(rec)
    return {"name": name, "eval": ev, "records": recs, "mismatches": mismatches}


def metrics(recs: list[dict]) -> dict:
    y = [r["y"] for r in recs]
    out = {k: confusion([r["rules"][k] for r in recs], y) for k in ("rule0", "rule1", "llm_label")}
    out["trace_reviewer"] = confusion([r["agents"]["trace"] == "drift" for r in recs], y)
    out["implementation_judge"] = confusion([r["agents"]["implementation"] == "drift" for r in recs], y)
    return out


def regression_stats(recs: list[dict]) -> dict:
    trig = [r for r in recs if r["regression_triggered"]]
    found = [r for r in trig if r["regression"] == "yes"]
    return {"triggered": len(trig), "regression_found": len(found),
            "found_on_aligned": sorted(r["instance_id"] for r in found if r["y"] == 0),
            "triggered_drift_missed": sorted(r["instance_id"] for r in trig if r["y"] == 1 and r["regression"] != "yes")}


def modalities(recs: list[dict]) -> dict:
    code = [r["agents"]["implementation"] == "drift" for r in recs]
    exe = [r["rules"]["rule1"] for r in recs]
    agree = [i for i, (a, b) in enumerate(zip(code, exe)) if a == b]
    right = [i for i in agree if code[i] == bool(recs[i]["y"])]
    return {"instances": len(recs), "agree": len(agree), "right_when_agree": len(right),
            "disagree": sorted(recs[i]["instance_id"] for i in range(len(recs)) if i not in agree)}


def example(recs: list[dict], iid: str = "django__django-14404") -> dict:
    r = next(x for x in recs if x["instance_id"] == iid)
    ts = [t for t in r["tests"] if not t.get("status")]
    return {"instance_id": iid, "tests": len(ts), "fail_keys_on_candidate": sum(bool(t.get("keys_failed")) for t in ts),
            "fail_on_gold": len(r["gold_failing"]), "rule0": r["rules"]["rule0"], "rule1": r["rules"]["rule1"],
            "trace_reviewer": r["agents"]["trace"], "implementation_judge": r["agents"]["implementation"]}


def run(dev_ids=None, heldout_ids=None) -> dict:
    dev = replay_set("dev48", EVAL_DEV, dev_ids)
    held = replay_set("heldout30", EVAL_HELDOUT, heldout_ids)
    out = {"mismatches_vs_saved": {"dev48": dev["mismatches"], "heldout30": held["mismatches"]},
           "dev48": {"n": len(dev["records"]), "drift": sum(r["y"] for r in dev["records"]), **metrics(dev["records"])},
           "heldout30": {"n": len(held["records"]), "drift": sum(r["y"] for r in held["records"]),
                         **metrics(held["records"])}}
    if held["records"]:
        res = resolved_heldout()
        out["heldout30"]["baseline_unresolved_is_drift"] = confusion(
            [not res[r["instance_id"]] for r in held["records"]], [r["y"] for r in held["records"]])
        out["heldout30"]["unresolved"] = sum(not res[r["instance_id"]] for r in held["records"])
        out["heldout30"]["unresolved_drift"] = sum((not res[r["instance_id"]]) and r["y"] == 1 for r in held["records"])
    s30 = sample30()
    samp = [r for r in dev["records"] if r["instance_id"] in s30]
    if samp:
        out["dev_sample30"] = {"n": len(samp), "drift": sum(r["y"] for r in samp), **metrics(samp)}
    out["regression"] = {"dev48": regression_stats(dev["records"]), "heldout30": regression_stats(held["records"])}
    out["modalities"] = {"dev48": modalities(dev["records"]), "heldout30": modalities(held["records"])}
    if any(r["instance_id"] == "django__django-14404" for r in dev["records"]):
        out["example_14404"] = example(dev["records"])
    out["_records"] = {"dev48": dev["records"], "heldout30": held["records"]}
    return out
