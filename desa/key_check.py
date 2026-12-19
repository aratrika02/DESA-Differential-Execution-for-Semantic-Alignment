"""Grader-side gold check of the answer keys (DESA phase 1). Gold is used here only to judge the keys; nothing
from this check goes back to any agent.

The loop validated every key on BUGGY only, so a key's on_fix side (what a correct fix must produce) is untested.
This runs the loop's suite on the GOLD version (fresh sandbox, gold patch applied, same runner as phase 2, `repeat`
runs, no trace) and checks, per test:
  every expectation's on_fix must hold on gold, in every run:
    ok               holds
    fails_on_gold    must_change / must_add: gold does not produce what the key demands (wrong or over-specific key,
                     or the test probes something gold does not fix)
    breaks_on_gold   must_not_break: gold changes behaviour the key says must stay
    missing          the observation is absent on gold
  test level: broken_on_gold (timeout / crash outside case() / no observations), flaky_on_gold (runs differ),
              passes_gold (every check ok), else fails_gold.
  T0 (reproduction script, no key): marker on gold (BUG_NOT_REPRODUCED expected).
Also recorded per check: whether on_buggy still holds on gold (gold left the buggy behaviour in place).

  python -m desa.key_check --instance-id ID [--suite desa_out/loop/ID/<ts>/suite.json] [--repeat 3]
  python -m desa.key_check --instance-id ID --judge-only      # re-judge the saved gold runs
Writes <suite dir>/gold_check/gold_runs.json and key_check.json.
"""
import argparse
import json
from pathlib import Path

from desa.generate import ROOT, load_cfg, load_instance
from desa.keys import check
from desa.runner import load_suite, run_version

MARKERS = ("BUG_REPRODUCED", "BUG_NOT_REPRODUCED")


def marker(stdout):
    lines = [l.strip() for l in (stdout or "").splitlines() if l.strip() and not l.startswith("DESA_RESULT:")]
    return lines[-1] if lines and lines[-1] in MARKERS else None


def judge_test(x, rec):
    runs = rec["runs"]
    out = {"id": x["id"], "role": x.get("role"), "category": x.get("category"), "runs": len(runs)}
    if any(r["timed_out"] or r["exit_code"] is None for r in runs):
        out.update(verdict="broken_on_gold", reason="timeout")
        return out
    if x.get("category") == "reproduction":
        ms = [marker(r["stdout"]) for r in runs]
        out.update(markers=ms, exit_codes=[r["exit_code"] for r in runs],
                   verdict="passes_gold" if all(m == "BUG_NOT_REPRODUCED" for m in ms) else
                   ("flaky_on_gold" if len(set(ms)) > 1 else "fails_gold"))
        return out
    obs = [r["observations"] for r in runs]
    if any(o is None for o in obs) or any(r["exit_code"] != 0 for r in runs):
        out.update(verdict="broken_on_gold", reason=f"crash outside case() (exit {runs[0]['exit_code']})",
                   stderr_tail=runs[0]["stderr"][-1500:])
        return out
    flaky = any(json.dumps(o, sort_keys=True) != json.dumps(obs[0], sort_keys=True) for o in obs)
    checks = []
    for e in x.get("expectations") or []:
        fix = [check(e.get("on_fix"), o, e["obs"]) for o in obs]
        bug = [check(e.get("on_buggy"), o, e["obs"]) for o in obs] if e.get("on_buggy") else None
        if any(e["obs"] not in o for o in obs):
            v = "missing"
        elif all(f is True for f in fix):
            v = "ok"
        else:
            v = "breaks_on_gold" if e["kind"] == "must_not_break" else "fails_on_gold"
        checks.append({"id": e["id"], "kind": e["kind"], "obs": e["obs"], "verdict": v, "on_fix": e.get("on_fix"),
                       "gold_observed": obs[0].get(e["obs"], "<missing>"),
                       "on_buggy_still_holds_on_gold": (all(b is True for b in bug) if bug else None),
                       "note": e.get("note")})
    bad = [c for c in checks if c["verdict"] != "ok"]
    out.update(checks=checks, verdict="flaky_on_gold" if flaky else ("passes_gold" if not bad else "fails_gold"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--suite", help="default: desa_out/loop/<id>/<latest>/suite.json")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--judge-only", action="store_true")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    iid = a.instance_id
    if a.suite:
        sp = Path(a.suite)
    else:
        base = ROOT / cfg["paths"]["loop_out"] / iid
        sp = base / (base / "latest.txt").read_text(encoding="utf-8").strip() / "suite.json"
    suite, sdir = load_suite(cfg, iid, sp)
    out = sdir / "gold_check"
    out.mkdir(exist_ok=True)
    if a.judge_only:
        res = json.loads((out / "gold_runs.json").read_text(encoding="utf-8"))
    else:
        res = run_version(cfg, iid, "gold", sdir, suite["inputs"], a.repeat, False, inst=load_instance(cfg, iid))
        (out / "gold_runs.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    if res.get("error"):
        raise SystemExit(f"{iid}: {res['error']}")
    tests = [judge_test(x, res["inputs"][x["id"]]) for x in suite["inputs"]]
    n_checks = sum(len(t.get("checks") or []) for t in tests)
    n_ok = sum(1 for t in tests for c in t.get("checks") or [] if c["verdict"] == "ok")
    summary = {"instance_id": iid, "suite": str(sp.relative_to(ROOT)) if sp.is_relative_to(ROOT) else str(sp),
               "repeat": len(next(iter(res["inputs"].values()))["runs"]), "python": res.get("python"),
               "tests_passing_gold": sum(t["verdict"] == "passes_gold" for t in tests), "tests": len(tests),
               "checks_ok": n_ok, "checks": n_checks, "results": tests}
    (out / "key_check.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"{iid}: tests passing gold {summary['tests_passing_gold']}/{len(tests)}, checks ok {n_ok}/{n_checks} -> {out}")
    for t in tests:
        bad = [f"{c['id']} {c['kind']} {c['verdict']} (gold: {json.dumps(c['gold_observed'])[:120]})"
               for c in t.get("checks") or [] if c["verdict"] != "ok"]
        extra = f" markers={t.get('markers')}" if t.get("markers") else (f" {t.get('reason')}" if t.get("reason") else "")
        print(f"  {t['id']:6s} {str(t.get('role'))[:5]:5s} {t['verdict']:14s}{extra}" + (" | " + "; ".join(bad) if bad else ""))


if __name__ == "__main__":
    main()
