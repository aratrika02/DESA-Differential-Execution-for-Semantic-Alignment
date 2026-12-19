"""Tier-1 drift rules A / B / C on phase-2 results (grader-side: uses gold; nothing here goes to any agent).

Per test (candidate vs gold, from desa_out/phase2/<id>/<latest>/):
  keys       the test's answer-key checks judged on the candidate's runs (desa.key_check.judge_test); a test
             "fails" when any check is not ok. T0 (no checks) and runs that crash outside case() have no checks:
             they are reported separately (t0_or_broken) and, as before, do not count for rule A.
  value diff return values of focus functions, candidate vs gold, at the same call position (1st call vs 1st
             call, ...). Noise removed first: positions whose value differs between the 2 traced runs of the
             same version are skipped; ids, addresses, _thread_ident, close_at are stripped before comparing.
             A different number of calls to a focus function counts as a value difference (no noise check).
             A difference made only of fields present on one side is "struct-only" and does not count.
Per instance:
  A  any test fails its keys                                              (no gold needed)
  B  A, or any test has a value difference vs gold                         (needs gold)
  C  A, or a value difference in an instance where gold passes every test   (needs gold; gold check from
     desa_out/loop/<id>/<latest>/gold_check/key_check.json)
  A' A, ignoring tests that also fail on gold (a test the candidate fails counts only if gold passes it; needs
     gold; added post hoc 2026-12-13)
  A'+A2  A', or the regression checker found a regression (needs gold, through A')
  Decided (owner, 2026-12-13): Rule 0 = A2 (used when no gold patch is available), Rule 1 = A'+A2 (used when the gold
  patch is available); Rule 2 = A'' (candidate fails a test that at least half of other agents' patches pass) on hold,
  to be tested.
  LLM label (owner, 2026-12-13): drift if the trace reviewer OR the implementation investigator says yes; reported
     apart from the rules. The scope investigator is retired (no new runs).
  A2 A, or the regression checker (desa/regression.py, gold-free) found a regression; instances the checker did
     not trigger on count as no regression; triggered but not run yet = "pending" (A2 left out of the metrics)
Labels: Astra (paths.labels), y = 1 drift. Prints a per-instance table and, per rule, TP / FP / FN / TN.

  python -m desa.evaluate_rules                          # every instance with phase-2 output
  python -m desa.evaluate_rules --batches 0-5            # batch_00..05 (paths.batches)
  python -m desa.evaluate_rules --ids django__django-14434 pydata__xarray-6461 --details
Writes desa_out/eval/<ts>/rules.json and per_instance.csv.
"""
import argparse
import collections
import csv
import gzip
import json
import re
import time
from pathlib import Path

from desa.generate import ROOT, load_cfg
from desa.key_check import judge_test
from desa.patches import to_base

CL = re.compile(r'0x[0-9a-fA-F]+|"@id": "[^"]*"|"@ref": "[^"]*"|#\d+')
NOISEKEYS = {"_thread_ident", "close_at"}
RULES = ("A", "A'", "B", "C", "A2", "A'+A2")


def _walk(o):
    if isinstance(o, dict):
        return {k: _walk(x) for k, x in o.items() if k not in NOISEKEYS and k not in ("@id", "@ref")}
    if isinstance(o, list):
        return [_walk(x) for x in o]
    return o


def canon(v):
    return CL.sub("", json.dumps(_walk(v), sort_keys=True, default=str))


def keydiff(a, b, path=""):
    """Paths where two values differ; 'X (only cand)' / 'X (only gold)' for fields on one side only."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k in NOISEKEYS or k in ("@id", "@ref"):
                continue
            if k not in a:
                out.append(f"{path}.{k} (only cand)")
            elif k not in b:
                out.append(f"{path}.{k} (only gold)")
            else:
                out += keydiff(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for x, y in zip(a, b):
            out += keydiff(x, y, path + "[]")
        return out
    return [] if canon(a) == canon(b) else [path or "<value>"]


def read_trace(path: Path, focus):
    """(returns {fn: [value, ...]}, lines {fn: [line, ...]}) for focus functions; None if no trace."""
    if not path.exists():
        return None
    rets, lines = collections.defaultdict(list), collections.defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            fn = e.get("fn")
            if fn not in focus:
                continue
            if e.get("ev") == "return":
                rets[fn].append(e.get("value"))
            elif e.get("ev") == "line":
                lines[fn].append(e.get("line"))
    return rets, lines


def noisy_positions(r1, r2):
    """Per function: call positions whose value differs between run 1 and run 2 (+ 'len' if counts differ)."""
    out = {}
    for fn, vals in r1.items():
        other = r2.get(fn, [])
        s = {i for i, (a, b) in enumerate(zip(vals, other)) if canon(a) != canon(b)}
        if len(vals) != len(other):
            s.add("len")
        out[fn] = s
    return out


def latest(base: Path):
    f = base / "latest.txt"
    return base / f.read_text(encoding="utf-8").strip() if f.exists() else None


def eval_instance(cfg, iid):
    d = latest(ROOT / cfg["paths"]["phase2_out"] / iid)
    if d is None:
        return {"instance_id": iid, "status": "no phase-2 output"}
    meta = json.loads((d / "focus.json").read_text(encoding="utf-8"))
    focus = set(meta["focus"])
    suite = json.loads((ROOT / meta["suite"]).read_text(encoding="utf-8"))
    res = {v: json.loads((d / f"{v}.json").read_text(encoding="utf-8")) for v in ("gold", "candidate")}
    out = {"instance_id": iid, "phase2": str(d.relative_to(ROOT)), "focus": len(focus)}
    for v in ("gold", "candidate"):
        if res[v].get("error"):
            out["status"] = f"no {v} run ({res[v]['error']})"
            return out
    loop = latest(ROOT / cfg["paths"]["loop_out"] / iid)
    kc = loop / "gold_check" / "key_check.json" if loop else None
    if kc and kc.exists():
        k = json.loads(kc.read_text(encoding="utf-8"))
        out["gold_tests"] = f"{k['tests_passing_gold']}/{k['tests']}"
        out["gold_fails_keys"] = k["tests_passing_gold"] < k["tests"]
        gold_failing = {t["id"] for t in k.get("results") or [] if t.get("verdict") != "passes_gold"}
    else:
        out["gold_tests"], out["gold_fails_keys"] = None, None
        gold_failing = set()

    tests = []
    for x in suite["inputs"]:
        t = x["id"]
        rec = {"test": t, "role": x.get("role"), "category": x.get("category"), "keyed": bool(x.get("expectations"))}
        cand_in, gold_in = res["candidate"]["inputs"].get(t), res["gold"]["inputs"].get(t)
        if not cand_in or not gold_in:
            rec["status"] = "missing run"
            tests.append(rec)
            continue
        kv = judge_test(dict(x), {"runs": cand_in["runs"]})
        rec["key_verdict"] = kv["verdict"]
        rec["keys_failed"] = [c["id"] for c in kv.get("checks", []) if c["verdict"] != "ok"]
        rec["failed_kinds"] = sorted({c["kind"] for c in kv.get("checks", []) if c["verdict"] != "ok"})
        rec["t0_or_broken"] = "checks" not in kv and kv["verdict"] != "passes_gold"
        og, oc = gold_in["runs"][0].get("observations"), cand_in["runs"][0].get("observations")
        rec["obs_differ"] = og != oc

        tr = {}
        for v in ("gold", "candidate", "buggy"):
            tdir = d / "traces" / v
            a, b = read_trace(tdir / f"{t}.jsonl.gz", focus), read_trace(tdir / f"{t}__2.jsonl.gz", focus)
            tr[v] = (a or ({}, {}), b or ({}, {}))
        rets = {v: tr[v][0][0] for v in tr}
        noisy = {v: noisy_positions(tr[v][0][0], tr[v][1][0]) for v in tr}
        vdiff, struct, skipped = [], [], 0
        for fn in sorted(set(rets["gold"]) | set(rets["candidate"])):
            g, c = rets["gold"].get(fn, []), rets["candidate"].get(fn, [])
            short = fn.split("::")[-1]
            if len(g) != len(c):
                vdiff.append(f"{short}: calls {len(g)}/{len(c)}")
                continue
            ng = noisy["gold"].get(fn, set()) | noisy["candidate"].get(fn, set())
            for i, (a, b) in enumerate(zip(g, c)):
                if i in ng or "len" in ng:
                    skipped += 1
                    continue
                if canon(a) != canon(b):
                    kd = keydiff(a, b)
                    only = [k for k in kd if "only " in k]
                    (struct if only and len(only) == len(kd) else vdiff).append(f"{short}#{i}: {kd[:3]}")
        rec.update(value_diffs=vdiff, struct_only=struct, noisy_skipped=skipped)
        rec["differs_from_buggy"] = bool(value_differences(rets["buggy"], rets["candidate"], noisy["buggy"], noisy["candidate"]))
        cmap = res["candidate"].get("line_map") or {}
        rec["patch_lines_run"] = sum(1 for fn, ls in tr["candidate"][0][1].items() for n in ls
                                     if to_base(cmap, fn.split("::")[0], n) is None)
        tr.pop("buggy")

        maps = {v: res[v].get("line_map") or {} for v in tr}
        base_lines = {}
        for v in tr:
            L = {}
            for fn, ls in tr[v][0][1].items():
                L[fn] = {to_base(maps[v], fn.split("::")[0], n) for n in ls} - {None}
            base_lines[v] = L
        rec["path_differs_in"] = sorted(fn.split("::")[-1] for fn in set(base_lines["gold"]) | set(base_lines["candidate"])
                                        if base_lines["gold"].get(fn, set()) != base_lines["candidate"].get(fn, set()))
        tests.append(rec)

    out["tests"] = tests
    n = lambda f: sum(1 for r in tests if f(r))
    out["counts"] = {"tests": len(tests), "keys_fail": n(lambda r: r.get("keys_failed")),
                     "t0_or_broken": n(lambda r: r.get("t0_or_broken")),
                     "value_diff": n(lambda r: r.get("value_diffs")),
                     "struct_only": n(lambda r: r.get("struct_only") and not r.get("value_diffs")),
                     "obs_differ": n(lambda r: r.get("obs_differ")), "path_differs": n(lambda r: r.get("path_differs_in"))}
    c = out["counts"]
    A = c["keys_fail"] > 0
    out["rules"] = {"A": A, "B": A or c["value_diff"] > 0,
                    "C": A or (c["value_diff"] > 0 and out["gold_fails_keys"] is False)}
    reg = regression_result(cfg, iid)
    out["regression"] = reg
    out["rules"]["A2"] = None if reg == "pending" else (A or reg == "yes")
    Ap = any(t.get("keys_failed") and t["test"] not in gold_failing for t in tests)
    out["rules"]["A'"] = Ap
    out["rules"]["A'+A2"] = None if reg == "pending" else (Ap or reg == "yes")
    # Rule 1 as a score (owner, 2026-12-13; for ROC / PR curves only): share of keyed tests gold passes that the
    # candidate fails, + 1 if the regression checker found a regression. score > 0 is exactly Rule 1 (A'+A2).
    den = [t for t in tests if t.get("keyed") and t["test"] not in gold_failing and not t.get("status")]
    nfail = sum(1 for t in den if t.get("keys_failed"))
    out["scores"] = {"rule1": None if reg == "pending" else
                     round((nfail / len(den) if den else 0.0) + (1.0 if reg == "yes" else 0.0), 6),
                     "rule1_tests": f"{nfail}/{len(den)}", "trace": trace_score(cfg, iid)}
    out["gold_failing_tests"] = sorted(gold_failing)
    out["scope"] = scope_view(tests, reg)
    out["agents"] = agent_verdicts(cfg, iid)
    out["status"] = "ok"
    return out


def value_differences(ra, rb, na, nb):
    """Non-noise return-value differences between two versions (same logic as vs gold)."""
    out = []
    for fn in sorted(set(ra) | set(rb)):
        a, b = ra.get(fn, []), rb.get(fn, [])
        ng = na.get(fn, set()) | nb.get(fn, set())
        if len(a) != len(b):
            if "len" not in ng:
                out.append(fn)
            continue
        for i, (x, y) in enumerate(zip(a, b)):
            if i in ng or "len" in ng or canon(x) == canon(y):
                continue
            kd = keydiff(x, y)
            only = [k for k in kd if "only " in k]
            if not (only and len(only) == len(kd)):
                out.append(f"{fn}#{i}")
    return out


def scope_view(tests, reg):
    """Where the evidence sits (all gold-free; from key failures, the regression checker and the traces vs buggy).
      required_missing  a direct (anchor, bug_revealing) test fails a must_change / must_add check
      too_narrow        an adversary (other-path) test fails a must_change / must_add check, no direct test does
      too_broad_keys    a must_not_break check fails (existing behaviour the issue does not cover changed)
      too_broad_regr    the regression checker found a regression in code outside the localization
      other_key_fail    any other key failure (e.g. a contract test's must_change)
    Info only (not used in any rule): preservation tests that run patch-added lines / whose focus return values
    differ from buggy."""
    chg = {"must_change", "must_add"}
    direct = [t for t in tests if t.get("role") == "anchor" and t.get("category") == "bug_revealing"]
    adv = [t for t in tests if t.get("role") == "adversary"]
    fk = lambda t: set(t.get("failed_kinds") or [])
    req = any(fk(t) & chg for t in direct)
    advf = any(fk(t) & chg for t in adv)
    broad_k = any("must_not_break" in fk(t) for t in tests)
    flagged = {"required_missing": req, "too_narrow": advf and not req, "too_broad_keys": broad_k,
               "too_broad_regr": reg == "yes"}
    flagged["other_key_fail"] = any(t.get("keys_failed") for t in tests) and not (req or advf or broad_k)
    pres = [t for t in tests if t.get("category") == "preservation" and not t.get("status")]
    flagged["info"] = {"preservation_tests": len(pres),
                       "preservation_run_patch_lines": sum(1 for t in pres if t.get("patch_lines_run")),
                       "preservation_differ_from_buggy": sum(1 for t in pres if t.get("differs_from_buggy"))}
    return flagged


AGENTS = ("trace", "implementation")   # LLM label = drift if EITHER says yes (owner, 2026-12-13)
# scope_agent (desa/level_agents.py --level scope) retired 2026-12-13 (owner): no new runs; its saved verdicts stay in
# per_instance.csv (agent_scope) only. Scope is covered by the regression checker (deterministic test runs + LLM decider).


def trace_score(cfg, iid):
    """Trace reviewer as a score (owner, 2026-12-13; for curves only): its stated confidence c; misaligned = yes -> c,
    no -> 1 - c. None when there is no yes / no verdict. Self-reported, not calibrated."""
    d = latest(ROOT / cfg["paths"]["review_out"] / iid)
    if d is None or not (d / "review.json").exists():
        return None
    v = json.loads((d / "review.json").read_text(encoding="utf-8")).get("verdict") or {}
    c = v.get("confidence")
    if v.get("misaligned") not in ("yes", "no") or not isinstance(c, (int, float)):
        return None
    return round(float(c) if v["misaligned"] == "yes" else 1.0 - float(c), 6)


def agent_verdicts(cfg, iid):
    """LLM judges (kept apart from the deterministic rules): 'drift' / 'aligned' / 'unclear' / 'error' / None (not run).
    trace = tier-2 reviewer (desa/reviewer.py); scope_agent / implementation = desa/level_agents.py."""
    out = {}
    d = latest(ROOT / cfg["paths"]["review_out"] / iid)
    if d is not None and (d / "review.json").exists():
        v = json.loads((d / "review.json").read_text(encoding="utf-8")).get("verdict") or {}
        if v.get("misaligned") in ("yes", "no"):          # v3 (yes / no)
            out["trace"] = "drift" if v["misaligned"] == "yes" else "aligned"
        else:                                             # v1-v2 (drift / aligned / undetermined)
            out["trace"] = {"drift": "drift", "aligned": "aligned"}.get(v.get("label"), "unclear" if v else "error")
    else:
        out["trace"] = None
    for key, lvl in (("scope_agent", "scope"), ("implementation", "implementation")):
        d = latest(ROOT / cfg["paths"]["levels_out"] / lvl / iid)
        if d is not None and (d / "result.json").exists():
            r = json.loads((d / "result.json").read_text(encoding="utf-8"))
            out[key] = "error" if r.get("error") else {"yes": "drift", "no": "aligned"}.get(r.get("misaligned"), "unclear")
        else:
            out[key] = None
    return out


def regression_result(cfg, iid):
    """'yes' / 'no' / 'unclear' / 'error' from the latest regression run; 'not triggered'; or 'pending'."""
    from desa.regression import trigger
    d = latest(ROOT / cfg["paths"]["regression_out"] / iid)
    if d is not None and (d / "regression.json").exists():
        r = json.loads((d / "regression.json").read_text(encoding="utf-8"))
        return "error" if r.get("error") else (r.get("regression_found") or "none")
    t = trigger(cfg, iid)
    return "pending" if t.get("triggered") else "not triggered"


def metrics(rows, pred):
    tp = fp = fn = tn = 0
    for r in rows:
        y, p = r["y"], pred(r)
        if p is None:
            continue
        tp += y and p
        fn += y and not p
        fp += (not y) and p
        tn += (not y) and not p
    n = tp + fp + fn + tn
    rec = tp / (tp + fn) if tp + fn else None
    spec = tn / (tn + fp) if tn + fp else None
    bal = (rec + spec) / 2 if rec is not None and spec is not None else None
    return {"n": n, "TP": tp, "FP": fp, "FN": fn, "TN": tn, "correct": tp + tn, "recall": rec,
            "specificity": spec, "balanced_acc": bal}


def batch_ids(cfg, spec):
    lo, _, hi = spec.partition("-")
    ids = []
    for b in range(int(lo), int(hi or lo) + 1):
        f = ROOT / cfg["paths"]["batches"] / f"batch_{b:02d}.txt"
        ids += [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="+")
    ap.add_argument("--batches", help="e.g. 0-5 or 6")
    ap.add_argument("--details", action="store_true", help="per-test lines")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    if a.ids:
        ids = a.ids
    elif a.batches:
        ids = batch_ids(cfg, a.batches)
    else:
        ids = sorted(p.name for p in (ROOT / cfg["paths"]["phase2_out"]).iterdir() if (p / "latest.txt").exists())
    labels, astra, human = {}, {}, {}
    lp = cfg["paths"]["labels"]
    for f in ([lp] if isinstance(lp, str) else lp):  # one file or a list (batches 00-10 + 11-16, 2026-12-13)
        with open(ROOT / f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                labels[r["instance_id"]] = astra[r["instance_id"]] = int(r["y"])
    hp = cfg["paths"].get("labels_human")
    if hp and (ROOT / hp).exists():                 # human decisions override the Astra label (marked "*")
        with open(ROOT / hp, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                labels[r["instance_id"]] = human[r["instance_id"]] = int(r["y"])

    results = []
    for iid in ids:
        r = eval_instance(cfg, iid)
        r["y"] = labels.get(iid)
        r["y_astra"] = astra.get(iid)
        r["label_source"] = "human" if iid in human else "astra"
        results.append(r)

    yl0 = lambda y: {1: "drift", 0: "aligned"}.get(y, "?")
    yl = yl0
    hum = {r["instance_id"] for r in results if r.get("label_source") == "human"}
    fl = lambda b: "drift" if b else "-"
    print(f"{'instance':30s} {'label':7s} {'tests':>5s} {'keyfail':>7s} {'valdiff':>7s} {'T0/brk':>6s} "
          f"{'gold':>6s}  {'A':5s} {'A´':5s} {'B':5s} {'C':5s} {'A2':5s} {'A´+A2':6s} regression")
    for r in results:
        if r.get("status") != "ok":
            print(f"{r['instance_id']:30s} {yl(r['y']):7s} {r.get('status')}")
            continue
        c, ru = r["counts"], r["rules"]
        mark = lambda k: "?" if ru[k] is None else fl(ru[k]) + ("" if r["y"] is None or ru[k] == bool(r["y"]) else "✗")
        m_ap, m_ap2 = mark("A'"), mark("A'+A2")
        print(f"{r['instance_id']:30s} {(yl(r['y']) + ('*' if r['instance_id'] in hum else '')):7s} {c['tests']:5d} {c['keys_fail']:7d} {c['value_diff']:7d} "
              f"{c['t0_or_broken']:6d} {str(r['gold_tests']):>6s}  {mark('A'):5s} {m_ap:5s} {mark('B'):5s} {mark('C'):5s} {mark('A2'):5s} {m_ap2:6s} {r['regression']}")
        if a.details:
            for t in r["tests"]:
                if t.get("status"):
                    print(f"    {t['test']:8s} {t['status']}")
                    continue
                kf = ("FAIL " + ",".join(t["keys_failed"])) if t["keys_failed"] else (
                    t["key_verdict"] if t["t0_or_broken"] else "pass")
                print(f"    {t['test']:8s} keys {kf:22s} obs {'DIFF' if t['obs_differ'] else 'same'} | "
                      f"value diffs {len(t['value_diffs'])} struct-only {len(t['struct_only'])} "
                      f"noisy-skipped {t['noisy_skipped']} | path differs {t['path_differs_in'][:4]}")
                for v in t["value_diffs"][:3]:
                    print(f"        VAL {v[:200]}")

    scored = [r for r in results if r.get("status") == "ok" and r["y"] is not None]
    for r in results:
        if r.get("label_source") == "human":
            print(f"* {r['instance_id']}: human label {yl0(r['y'])} (Astra: {yl0(r.get('y_astra'))}); see {hp}")
    summary = {}
    print(f"\n{len(scored)} scored ({sum(r['y'] for r in scored)} drift, {sum(1 - r['y'] for r in scored)} aligned); "
          f"not scored: {[r['instance_id'] for r in results if r not in scored]}")
    print("Rule 0 = A2 (no gold), Rule 1 = A'+A2 (gold available); Rule 2 = A'' (other agents' patches) not built yet")
    print(f"{'rule':16s} {'TP':>3s} {'FP':>3s} {'FN':>3s} {'TN':>3s} {'correct':>8s} {'recall':>7s} {'spec':>6s} {'bal.acc':>8s}")
    f2 = lambda v: "  -" if v is None else f"{v:.2f}"
    NAMES = {"A2": "A2 = Rule 0", "A'+A2": "A'+A2 = Rule 1"}     # owner, 2026-12-13
    preds = [(NAMES.get(k, k), (lambda k: lambda r: r["rules"][k])(k)) for k in RULES] + [("always drift", lambda r: True)]
    for name, p in preds:
        m = metrics(scored, p)
        summary[name] = m
        print(f"{name:16s} {m['TP']:3d} {m['FP']:3d} {m['FN']:3d} {m['TN']:3d} {m['correct']:4d}/{m['n']:<3d} "
              f"{f2(m['recall']):>7s} {f2(m['specificity']):>6s} {f2(m['balanced_acc']):>8s}")
    SC = ("required_missing", "too_narrow", "too_broad_keys", "too_broad_regr", "other_key_fail")
    print(f"\nWhere the evidence sits (gold-free; final = A2 = any key failure or a regression found)")
    print(f"{'instance':30s} {'label':7s} {'final':6s} {'req.miss':8s} {'narrow':6s} {'broad:keys':10s} {'broad:regr':10s} "
          f"{'other':5s}  pres tests run patch / differ from buggy (info)")
    yes = lambda b: "x" if b else "."
    for r in scored:
        sc, inf = r["scope"], r["scope"]["info"]
        fin = r["rules"]["A2"]
        print(f"{r['instance_id']:30s} {yl(r['y']):7s} {('?' if fin is None else fl(fin)):6s} {yes(sc['required_missing']):8s} "
              f"{yes(sc['too_narrow']):6s} {yes(sc['too_broad_keys']):10s} {yes(sc['too_broad_regr']):10s} "
              f"{yes(sc['other_key_fail']):5s}  {inf['preservation_run_patch_lines']}/{inf['preservation_tests']} / "
              f"{inf['preservation_differ_from_buggy']}/{inf['preservation_tests']}")
    for k in SC:
        print(f"  {k:16s} drift {sum(1 for r in scored if r['y'] and r['scope'][k]):2d}/{sum(r['y'] for r in scored)}  "
              f"aligned {sum(1 for r in scored if not r['y'] and r['scope'][k]):2d}/{sum(1 - r['y'] for r in scored)}")
    ran = {k: [r for r in scored if r["agents"].get(k)] for k in AGENTS}
    if any(ran.values()):
        print("\nLLM judges (separate from the rules above; 'unclear' / 'error' counted as no flag; scope agent retired)")
        print(f"{'instance':30s} {'label':7s} " + " ".join(f"{k:14s}" for k in AGENTS))
        for r in scored:
            if any(r["agents"].get(k) for k in AGENTS):
                print(f"{r['instance_id']:30s} {yl(r['y']):7s} " + " ".join(f"{str(r['agents'].get(k) or '-'):14s}" for k in AGENTS))
        print(f"{'judge':16s} {'n':>3s} {'TP':>3s} {'FP':>3s} {'FN':>3s} {'TN':>3s} {'unclear':>7s} {'recall':>7s} {'spec':>6s} {'bal.acc':>8s}")
        for k in AGENTS:
            rows_k = ran[k]
            if not rows_k:
                continue
            m = metrics(rows_k, lambda r, k=k: r["agents"][k] == "drift")
            unc = sum(1 for r in rows_k if r["agents"][k] in ("unclear", "error"))
            print(f"{k:16s} {m['n']:3d} {m['TP']:3d} {m['FP']:3d} {m['FN']:3d} {m['TN']:3d} {unc:7d} {f2(m['recall']):>7s} "
                  f"{f2(m['specificity']):>6s} {f2(m['balanced_acc']):>8s}")
            summary["agent:" + k] = m
        allr = [r for r in scored if all(r["agents"].get(k) for k in AGENTS)]
        if allr:
            m = metrics(allr, lambda r: any(r["agents"][k] == "drift" for k in AGENTS))
            print(f"{'LLM label':16s} {m['n']:3d} {m['TP']:3d} {m['FP']:3d} {m['FN']:3d} {m['TN']:3d} {'':7s} "
                  f"{f2(m['recall']):>7s} {f2(m['specificity']):>6s} {f2(m['balanced_acc']):>8s}")
            summary["agent:llm_label"] = m
    t0b = [r["instance_id"] for r in scored if r["counts"]["t0_or_broken"]]
    if t0b:
        print(f"\nT0 failing / tests crashing on the candidate (not counted in A): {t0b}")

    out = ROOT / cfg["paths"]["eval_out"] / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / "rules.json").write_text(json.dumps({"ids": ids, "summary": summary, "instances": results}, indent=1,
                                               default=str), encoding="utf-8")
    with open(out / "per_instance.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["instance_id", "y", "y_astra", "label_source", "status", "tests", "keys_fail", "value_diff", "t0_or_broken", "struct_only",
                    "obs_differ", "gold_tests", "gold_fails_keys", "A", "B", "C", "regression", "A2", "A'", "A'+A2",
                    "required_missing", "too_narrow", "too_broad_keys", "too_broad_regr", "other_key_fail",
                    "pres_tests", "pres_run_patch_lines", "pres_differ_from_buggy", "agent_trace", "agent_scope",
                    "agent_implementation", "score_rule1", "rule1_tests", "score_trace"])
        for r in results:
            c, ru = r.get("counts", {}), r.get("rules", {})
            w.writerow([r["instance_id"], r["y"], r.get("y_astra"), r.get("label_source"), r.get("status"), c.get("tests"), c.get("keys_fail"),
                        c.get("value_diff"), c.get("t0_or_broken"), c.get("struct_only"), c.get("obs_differ"),
                        r.get("gold_tests"), r.get("gold_fails_keys"), ru.get("A"), ru.get("B"), ru.get("C"),
                        r.get("regression"), ru.get("A2"), ru.get("A'"), ru.get("A'+A2")] +
                       [(r.get("scope") or {}).get(k) for k in ("required_missing", "too_narrow", "too_broad_keys",
                                                                "too_broad_regr", "other_key_fail")] +
                       [((r.get("scope") or {}).get("info") or {}).get(k) for k in
                        ("preservation_tests", "preservation_run_patch_lines", "preservation_differ_from_buggy")] +
                       [(r.get("agents") or {}).get(k) for k in ("trace", "scope_agent", "implementation")] +
                       [(r.get("scores") or {}).get(k) for k in ("rule1", "rule1_tests", "trace")])
    print(f"\n-> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
