"""Replay of the DESA ablations (report Sections 3.7, 4.7), from stored suites, runs, loop logs and verdicts.

  V2      anchor tests only (adversary tests removed)         V8a  anchor round 1 only
  V2-ctrl as many random anchor tests removed as there are adversary tests (1000 draws, seed 0)
  V0      no generated tests (rules = regression checker only)
  V-noval the Full suites with their ORIGINAL answer keys (as first written, read from the loop log), i.e. without
          the validator's pruning on the buggy code
  V-single one LLM call wrote the suite (desa_out/ablation_single), arms S (as generated) and S+val (validator rules
          on its one buggy run); dev-sample30 only
  Reviewer arms on dev-sample30: R-full (saved review), R-single, R-none (no tests / traces), R-noexec (no tests /
          traces, helper cannot run code), from desa_out/review_ablation.
Same rule definitions as desa/analysis/ablation_phase1.py, ablation_novalidation.py and ablation_single_score.py.
"""
from __future__ import annotations

import random

from src.replay.common import confusion, latest, path, read_json, sample30

VARIANTS = {
    "Full": lambda t: True,
    "V2": lambda t: t["role"] != "adversary",
    "V8a": lambda t: t["role"] != "adversary" and (t["role"] != "anchor" or t["round"] == 1),
    "V0": lambda t: False,
}


def _rules(rec, keep):
    ts = [t for t in rec["tests"] if keep(t) and not t.get("status")]
    reg = rec["regression"] == "yes"
    A = any(t.get("keys_failed") for t in ts)
    Ap = any(t.get("keys_failed") and t["gold_passes"] for t in ts)
    return {"rule0": A or reg, "rule1": Ap or reg}


def _bal(recs, preds):
    return confusion(preds, [r["y"] for r in recs])


def variants(recs: list[dict]) -> dict:
    out = {}
    for v, keep in VARIANTS.items():
        for rule in ("rule0", "rule1"):
            out[f"{v}|{rule}"] = _bal(recs, [_rules(r, keep)[rule] for r in recs])
    rng = random.Random(0)
    for rule in ("rule0", "rule1"):
        bals = []
        for _ in range(1000):
            p = []
            for r in recs:
                anc = [t["test"] for t in r["tests"] if t["role"] == "anchor"]
                nadv = sum(1 for t in r["tests"] if t["role"] == "adversary")
                drop = set(rng.sample(anc, min(nadv, len(anc))))
                p.append(_rules(r, lambda t: t["test"] not in drop)[rule])
            bals.append(_bal(recs, p)["balanced_acc"])
        out[f"V2-ctrl|{rule}"] = {"mean_balanced_acc": sum(bals) / len(bals)}
    return out


def drift_caught_only_by_adversary(recs: list[dict]) -> list[str]:
    out = []
    for r in recs:
        if r["y"] == 1 and _rules(r, VARIANTS["Full"])["rule0"] and not _rules(r, VARIANTS["V2"])["rule0"]:
            out.append(r["instance_id"])
    return out


# ---------- V-noval ----------

def original_keys(iid: str) -> dict:
    from fault_localization.parsing import extract_json
    d = latest(f"desa_out/loop/{iid}")
    keys = {}
    for e in read_json(d / "log.json"):
        if e["step"] not in ("anchor", "adversary") or not e.get("raw_text"):
            continue
        try:
            raw = extract_json(e["raw_text"])
        except ValueError:
            continue
        tests = raw.get("tests") if isinstance(raw, dict) and "tests" in raw else \
            [raw.get("test", raw)] if isinstance(raw, dict) else []
        for t in tests:
            if not isinstance(t, dict):
                continue
            tid = e.get("id") if e["step"] == "adversary" else t.get("id")
            if tid and t.get("expectations"):
                keys[tid] = t["expectations"]
    return keys


def validator_record(recs: list[dict]) -> dict:
    """What the validator did, from its own verdicts in the loop log (every test it ran, kept or not)."""
    checks = invalid = tests_dropped = 0
    touched = set()
    for r in recs:
        vs = []
        for e in read_json(latest(f"desa_out/loop/{r['instance_id']}") / "log.json"):
            if e["step"] == "anchor":
                vs += [x.get("verdict") or {} for x in e.get("results") or []]
            elif e["step"] == "adversary" and e.get("verdict"):
                vs.append(e["verdict"])
        for v in vs:
            ex = v.get("expectations") or []
            bad = sum(1 for q in ex if not q.get("valid"))
            checks += len(ex)
            invalid += bad
            tests_dropped += not v.get("kept")
            if bad:
                touched.add(r["instance_id"])
    return {"checks_judged": checks, "checks_dropped": invalid, "instances_with_dropped_checks": len(touched),
            "tests_dropped_whole": tests_dropped}


def novalidation(recs: list[dict]) -> dict:
    from desa.key_check import judge_test
    preds0, preds1 = [], []
    checks_orig = checks_kept = 0
    for r in recs:
        p2 = path(r["phase2"])
        suite = read_json(path(read_json(p2 / "focus.json")["suite"]))
        runs = {v: read_json(p2 / f"{v}.json") for v in ("gold", "candidate")}
        orig = original_keys(r["instance_id"])
        A = Ap = False
        for x in suite["inputs"]:
            if not x.get("expectations"):
                continue
            exps = orig.get(x["id"]) or x["expectations"]
            checks_orig += len(exps)
            checks_kept += len(x["expectations"])
            rc, rg = runs["candidate"]["inputs"].get(x["id"]), runs["gold"]["inputs"].get(x["id"])
            if not rc or not rg:
                continue
            y = dict(x, expectations=exps)
            kc = judge_test(y, {"runs": rc["runs"]})
            if any(c["verdict"] != "ok" for c in kc.get("checks", [])):
                A = True
                if judge_test(y, {"runs": rg["runs"]})["verdict"] == "passes_gold":
                    Ap = True
        reg = r["regression"] == "yes"
        preds0.append(A or reg)
        preds1.append(Ap or reg)
    full0 = [r["rules"]["rule0"] for r in recs]
    return {"rule0": _bal(recs, preds0), "rule1": _bal(recs, preds1),
            "rule0_newly_flagged_aligned": sorted(r["instance_id"] for r, a, b in zip(recs, full0, preds0)
                                                  if b and not a and r["y"] == 0),
            "rule0_newly_caught_drift": sorted(r["instance_id"] for r, a, b in zip(recs, full0, preds0)
                                               if b and not a and r["y"] == 1),
            "checks_put_back_in_final_suites": checks_orig - checks_kept,
            "validator": validator_record(recs)}


# ---------- V-single ----------

def single(recs: list[dict]) -> dict:
    from desa.key_check import judge_test
    from desa.validity import judge as judge_valid
    out = {}
    stats = {"keyed": 0, "dropped_tests": 0, "checks": 0, "checks_invalid": 0}
    preds = {k: [] for k in ("S|rule0", "S|rule1", "S+val|rule0", "S+val|rule1")}
    for r in recs:
        d = f"desa_out/ablation_single/{r['instance_id']}"
        suite = read_json(f"{d}/suite.json")
        runs = {v: read_json(f"{d}/runs/{v}.json") for v in ("buggy", "gold", "candidate")}
        reg = r["regression"] == "yes"
        for arm, use_val in (("S", False), ("S+val", True)):
            A = Ap = False
            for x in [x for x in suite["inputs"] if x.get("expectations")]:
                rb, rg, rc = (runs[v]["inputs"].get(x["id"]) if runs.get(v) and runs[v].get("inputs") else None
                              for v in ("buggy", "gold", "candidate"))
                if arm == "S+val":
                    stats["keyed"] += 1
                if not rg or not rc:
                    continue
                x = dict(x)
                if use_val:
                    stats["checks"] += len(x["expectations"])
                    vb = judge_valid(x, rb) if rb else {"kept": False}
                    valid = {e["id"] for e in vb.get("expectations") or [] if e["valid"]}
                    stats["checks_invalid"] += len(x["expectations"]) - len(valid)
                    if not vb.get("kept") or not valid:
                        stats["dropped_tests"] += 1
                        continue
                    x["expectations"] = [e for e in x["expectations"] if e["id"] in valid]
                kc = judge_test(x, {"runs": rc["runs"]})
                if [c for c in kc.get("checks", []) if c["verdict"] != "ok"]:
                    A = True
                    if judge_test(x, {"runs": rg["runs"]})["verdict"] == "passes_gold":
                        Ap = True
            preds[f"{arm}|rule0"].append(A or reg)
            preds[f"{arm}|rule1"].append(Ap or reg)
    for k, p in preds.items():
        out[k] = _bal(recs, p)
    out["validator_on_single"] = stats
    batch = read_json("desa_out/ablation_single/_batches/batch-1797590480-Z6ZXPQXz5gKGCVNQ5UDx.json")
    out["generation_cost_usd"] = batch["batch_usage"]["cost"]
    return out


def reviewer_arms(recs: list[dict]) -> dict:
    arms = {"R-full": "desa_out/review", "R-single": "desa_out/review_ablation/single",
            "R-none": "desa_out/review_ablation/notests", "R-noexec": "desa_out/review_ablation/noexec"}
    out = {}
    for arm, base in arms.items():
        p = []
        for r in recs:
            d = latest(f"{base}/{r['instance_id']}")
            v = (read_json(d / "review.json").get("verdict") or {}) if d is not None else {}
            p.append(v.get("misaligned") == "yes")
        out[arm] = _bal(recs, p)
    return out


def anchor_rounds(all_recs: list[dict]) -> dict:
    anc = [t for r in all_recs for t in r["tests"] if t["role"] == "anchor"]
    return {"anchor_tests": len(anc), "anchor_round1": sum(t["round"] == 1 for t in anc)}


def run(desa_records: dict) -> dict:
    dev, held = desa_records["dev48"], desa_records["heldout30"]
    s30 = sample30()
    samp = [r for r in dev if r["instance_id"] in s30]
    out = {"variants": {"dev48": variants(dev), "heldout30": variants(held), "dev_sample30": variants(samp)},
           "drift_caught_only_by_adversary": {"dev48": drift_caught_only_by_adversary(dev),
                                              "heldout30": drift_caught_only_by_adversary(held)},
           "anchor_rounds": anchor_rounds(dev + held),
           "novalidation": {"dev48": novalidation(dev), "heldout30": novalidation(held),
                            "dev_sample30": novalidation(samp)},
           "single": single(samp), "reviewer_arms_dev_sample30": reviewer_arms(samp)}
    return out
