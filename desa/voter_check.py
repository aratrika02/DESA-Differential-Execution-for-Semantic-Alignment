"""Validation step B: other agents' patches as a check on the answer keys (grader-side; report only).

Settings decided by the owner, 2026-12-13, before any run (config `voter_check:`):
  voters      9 SWE-bench submissions (experiment-6/submitted_candidates); benzi_october_run2 left out
              (same model and agent as benzi_october_run1)
  patches     each voter's original patch, new files at the repo root removed (same cleaning as the candidate);
              an empty patch = the voter abstains
  same as candidate   a voter patch that changes the same lines as our candidate (whitespace-normalised) is
              not run (not an independent vote); config voter_check.run_same_as_candidate: true runs them (tagged)
  gold copies voter patches that change the same lines as gold are run and tagged; rates are reported with
              and without them (main number: without). Gold is used only for this tag and for the gold-check
              column; nothing here goes to any agent
  benchmark_status (resolved / unresolved) is never used
  runs        the validated suite (desa_out/loop/<id>/<latest>/suite.json), plain runs, no trace, `repeat` runs
              per test, same runner and patch fallback as phase 2; judged with desa.key_check.judge_test
  per check   pass rate = voters where the check holds / voters with a result (flaky, broken or missing
              observation = no result); no rate below min_voters
  report only: no test or key is dropped; flags are for a human to look at

Flags (per check, rate without gold copies):
  voters_fail_gold_passes   gold passes the check, under half of the voters do (key may be over-specific)
  voters_pass_gold_fails    gold fails the check, at least half of the voters pass (voters side with the issue)

  python -m desa.voter_check --prepare                      # tag voter patches -> voters.csv (no sandbox)
  python -m desa.voter_check --list                         # "<instance> <voter>" still to run
  python -m desa.voter_check --instance-id ID --voter SUB   # one sandbox: run + judge
  python -m desa.voter_check --summarize                    # checks.csv, tests.csv, summary.json
Writes desa_out/voter_check/ (voters.csv, <id>/<voter>/runs.json + judged.json, checks.csv, tests.csv, summary.json).
"""
import argparse
import collections
import csv
import json
import re
import time
from pathlib import Path

from fault_localization.compare import drop_root_new_files
from desa.generate import ROOT, load_cfg, load_instance
from desa.key_check import judge_test
from desa.runner import load_suite, run_version, version_patch

TEST_VERDICT = {"passes_gold": "pass", "fails_gold": "fail", "flaky_on_gold": "flaky", "broken_on_gold": "broken"}
CHECK_VERDICT = {"ok": "pass", "fails_on_gold": "fail", "breaks_on_gold": "fail", "missing": "missing"}


def out_dir(cfg) -> Path:
    return ROOT / cfg["paths"]["voter_check_out"]


def changed_lines(patch: str):
    """{file: Counter of '+line' / '-line'} with whitespace normalised and blank lines dropped
    (the gold-equivalence test of experiment-6/exp_population/build_pool.py)."""
    out, cur = {}, None
    for l in (patch or "").splitlines():
        m = re.match(r"diff --git a/(\S+) b/(\S+)", l)
        if m:
            cur = m.group(2)
            out.setdefault(cur, collections.Counter())
            continue
        if cur and l[:1] in "+-" and not l.startswith(("+++", "---")):
            s = " ".join(l[1:].split())
            if s:
                out[cur][l[0] + s] += 1
    return {k: v for k, v in out.items() if v}


def suite_path(cfg, iid):
    base = ROOT / cfg["paths"]["loop_out"] / iid
    f = base / "latest.txt"
    return base / f.read_text(encoding="utf-8").strip() / "suite.json" if f.exists() else None


def instances(cfg):
    ids = []
    bdir = ROOT / cfg["paths"]["batches"]
    for f in sorted(bdir.glob("batch_*.txt")):
        ids += [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return ids


def prepare(cfg):
    vroot = ROOT / cfg["paths"]["voter_patches"]
    voters = cfg["voter_check"]["voters"]
    man = {(r["submission_id"], r["instance_id"]): r
           for r in csv.DictReader(open(vroot / "manifest.csv", encoding="utf-8"))}
    rows = []
    for iid in instances(cfg):
        inst = load_instance(cfg, iid)
        gold = changed_lines(inst["patch"])
        cand = changed_lines(version_patch(cfg, iid, "candidate", inst))
        for v in voters:
            m = man.get((v, iid))
            row = {"instance_id": iid, "voter": v, "model": m["model"] if m else "", "patch_path": "",
                   "status": "", "gold_copy": "", "same_as_candidate": "", "has_suite": suite_path(cfg, iid) is not None}
            if m is None:
                row["status"] = "no_patch_in_manifest"
            else:
                row["patch_path"] = str(Path(cfg["paths"]["voter_patches"]) / m["patch_path"])
                text = drop_root_new_files((vroot / m["patch_path"]).read_text(encoding="utf-8", errors="replace"))
                lines = changed_lines(text)
                if not text.strip() or not lines:
                    row["status"] = "empty"
                elif lines == cand and not cfg["voter_check"].get("run_same_as_candidate"):
                    row["status"] = "same_as_candidate"
                else:
                    row["status"] = "run"
                    row["gold_copy"] = lines == gold
                row["same_as_candidate"] = bool(lines) and lines == cand
            rows.append(row)
    od = out_dir(cfg)
    od.mkdir(parents=True, exist_ok=True)
    with open(od / "voters.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    c = collections.Counter(r["status"] for r in rows)
    print(f"{len(rows)} voter patches for {len(set(r['instance_id'] for r in rows))} instances: {dict(c)}; "
          f"gold copies among 'run': {sum(r['gold_copy'] is True for r in rows)}; "
          f"instances without a suite: {sum(1 for i in set(r['instance_id'] for r in rows) if not suite_path(cfg, i))}"
          f" -> {od / 'voters.csv'}")


def read_voters(cfg):
    p = out_dir(cfg) / "voters.csv"
    if not p.exists():
        raise SystemExit("run --prepare first")
    return list(csv.DictReader(open(p, encoding="utf-8")))


def judge(suite, res):
    tests = []
    for x in suite["inputs"]:
        rec = (res.get("inputs") or {}).get(x["id"])
        if rec is None:
            tests.append({"id": x["id"], "category": x.get("category"), "verdict": "no_run"})
            continue
        t = judge_test(x, rec)
        t["verdict"] = TEST_VERDICT.get(t["verdict"], t["verdict"])
        for c in t.get("checks") or []:
            c["verdict"] = CHECK_VERDICT.get(c["verdict"], c["verdict"])
            c["observed"] = c.pop("gold_observed", None)
            c.pop("on_buggy_still_holds_on_gold", None)
        tests.append(t)
    return tests


def run_one(cfg, iid, voter):
    row = next((r for r in read_voters(cfg) if r["instance_id"] == iid and r["voter"] == voter), None)
    if row is None or row["status"] != "run":
        raise SystemExit(f"{iid} {voter}: not to be run ({row and row['status']})")
    sp = suite_path(cfg, iid)
    suite, sdir = load_suite(cfg, iid, sp)
    patch = drop_root_new_files((ROOT / row["patch_path"]).read_text(encoding="utf-8", errors="replace"))
    od = out_dir(cfg) / iid / voter
    od.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    res = run_version(cfg, iid, "voter", sdir, suite["inputs"], cfg["voter_check"]["repeat"], False,
                      inst=load_instance(cfg, iid), patch_text=patch)
    res["voter"] = voter
    (od / "runs.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    if res.get("error"):
        (od / "judged.json").write_text(json.dumps({"instance_id": iid, "voter": voter, "error": res["error"],
                                                    "patch": res.get("patch")}, indent=1), encoding="utf-8")
        print(f"{iid} {voter}: {res['error']}")
        return
    tests = judge(suite, res)
    (od / "judged.json").write_text(json.dumps({"instance_id": iid, "voter": voter, "suite": str(sp.relative_to(ROOT)),
                                                "patch_method": (res.get("patch") or {}).get("method"),
                                                "tests": tests}, indent=1), encoding="utf-8")
    c = collections.Counter(t["verdict"] for t in tests)
    print(f"{iid} {voter}: {dict(c)} ({round(time.time() - t0)}s)", flush=True)


def todo(cfg):
    for r in read_voters(cfg):
        if r["status"] == "run" and r["has_suite"] == "True" and \
                not (out_dir(cfg) / r["instance_id"] / r["voter"] / "judged.json").exists():
            print(r["instance_id"], r["voter"])


def gold_checks(cfg, iid):
    sp = suite_path(cfg, iid)
    kc = sp.parent / "gold_check" / "key_check.json" if sp else None
    if not kc or not kc.exists():
        return {}, {}
    k = json.loads(kc.read_text(encoding="utf-8"))
    tv = {t["id"]: TEST_VERDICT.get(t["verdict"], t["verdict"]) for t in k["results"]}
    cv = {(t["id"], c["id"]): CHECK_VERDICT.get(c["verdict"], c["verdict"])
          for t in k["results"] for c in t.get("checks") or []}
    return tv, cv


def rate(votes, minv):
    n = sum(1 for v in votes if v in ("pass", "fail"))
    p = sum(1 for v in votes if v == "pass")
    return (round(p / n, 3) if n >= minv else None), p, n


def summarize(cfg):
    minv = cfg["voter_check"]["min_voters"]
    voters = read_voters(cfg)
    by_inst = collections.defaultdict(list)
    for r in voters:
        by_inst[r["instance_id"]].append(r)
    check_rows, test_rows, missing_runs, run_errors = [], [], [], []
    for iid, rows in by_inst.items():
        sp = suite_path(cfg, iid)
        if sp is None:
            continue
        suite = json.loads(sp.read_text(encoding="utf-8"))
        gtv, gcv = gold_checks(cfg, iid)
        judged = {}
        for r in rows:
            if r["status"] != "run":
                continue
            f = out_dir(cfg) / iid / r["voter"] / "judged.json"
            if not f.exists():
                missing_runs.append(f"{iid} {r['voter']}")
                continue
            j = json.loads(f.read_text(encoding="utf-8"))
            if j.get("error"):
                run_errors.append(f"{iid} {r['voter']}: {j['error']}")
                continue
            judged[r["voter"]] = (r["gold_copy"] == "True", {t["id"]: t for t in j["tests"]})
        abstain = sum(1 for r in rows if r["status"] in ("empty", "no_patch_in_manifest"))
        same_cand = sum(1 for r in rows if r["status"] == "same_as_candidate")
        for x in suite["inputs"]:
            tv = {v: (g, ts[x["id"]]["verdict"]) for v, (g, ts) in judged.items() if x["id"] in ts}
            all_v = [v for _, v in tv.values()]
            ng_v = [v for g, v in tv.values() if not g]
            ra, pa, na = rate(all_v, minv)
            rn, pn, nn = rate(ng_v, minv)
            test_rows.append({"instance_id": iid, "test": x["id"], "role": x.get("role"), "category": x.get("category"),
                              "gold": gtv.get(x["id"]), "voters_run": len(tv), "abstain_empty": abstain,
                              "same_as_candidate": same_cand,
                              "pass_all": pa, "n_all": na, "rate_all": ra, "pass_no_gold_copies": pn,
                              "n_no_gold_copies": nn, "rate_no_gold_copies": rn,
                              "flaky": all_v.count("flaky"), "broken": all_v.count("broken")})
            for e in x.get("expectations") or []:
                cv = {}
                for v, (g, ts) in judged.items():
                    t = ts.get(x["id"]) or {}
                    if t.get("verdict") in ("flaky", "broken", "no_run"):
                        cv[v] = (g, t["verdict"])
                        continue
                    c = next((c for c in t.get("checks") or [] if c["id"] == e["id"]), None)
                    if c is not None:
                        cv[v] = (g, c["verdict"])
                all_v = [v for _, v in cv.values()]
                ng_v = [v for g, v in cv.values() if not g]
                ra, pa, na = rate(all_v, minv)
                rn, pn, nn = rate(ng_v, minv)
                gold = gcv.get((x["id"], e["id"]))
                flag = ""
                if rn is not None and gold == "pass" and rn < 0.5:
                    flag = "voters_fail_gold_passes"
                elif rn is not None and gold == "fail" and rn >= 0.5:
                    flag = "voters_pass_gold_fails"
                check_rows.append({"instance_id": iid, "test": x["id"], "check": e["id"], "kind": e["kind"],
                                   "role": x.get("role"), "category": x.get("category"), "obs": e["obs"],
                                   "gold": gold, "pass_all": pa, "n_all": na, "rate_all": ra,
                                   "pass_no_gold_copies": pn, "n_no_gold_copies": nn, "rate_no_gold_copies": rn,
                                   "no_result": sum(1 for v in all_v if v not in ("pass", "fail")), "flag": flag,
                                   "failing_voters": ";".join(sorted(v for v, (g, s) in cv.items() if s == "fail"))})
    od = out_dir(cfg)
    for name, rows in (("checks.csv", check_rows), ("tests.csv", test_rows)):
        if rows:
            with open(od / name, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    rated = [r for r in check_rows if r["rate_no_gold_copies"] is not None]
    summary = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "min_voters": minv,
               "instances": len({r["instance_id"] for r in check_rows}), "tests": len(test_rows),
               "checks": len(check_rows), "checks_rated": len(rated),
               "flags": dict(collections.Counter(r["flag"] for r in check_rows if r["flag"])),
               "missing_runs": missing_runs, "run_errors": run_errors}
    (od / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"instances {summary['instances']}, tests {summary['tests']}, checks {summary['checks']} "
          f"(rated without gold copies: {len(rated)}); flags {summary['flags']}; "
          f"runs missing {len(missing_runs)}, run errors {len(run_errors)} -> {od}")
    for r in check_rows:
        if r["flag"]:
            print(f"  {r['instance_id']:28s} {r['test']:6s} {r['check']:4s} {r['kind']:14s} gold={str(r['gold']):5s} "
                  f"{r['pass_no_gold_copies']}/{r['n_no_gold_copies']} (all {r['pass_all']}/{r['n_all']}) {r['flag']}")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--prepare", action="store_true")
    g.add_argument("--list", action="store_true")
    g.add_argument("--summarize", action="store_true")
    g.add_argument("--instance-id")
    ap.add_argument("--voter")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    if a.prepare:
        prepare(cfg)
    elif a.list:
        todo(cfg)
    elif a.summarize:
        summarize(cfg)
    else:
        if not a.voter:
            ap.error("--instance-id needs --voter")
        run_one(cfg, a.instance_id, a.voter)


if __name__ == "__main__":
    main()
