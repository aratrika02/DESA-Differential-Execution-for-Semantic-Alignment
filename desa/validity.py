"""DESA step 4: validity check on the BUGGY version only (no patch involved).

Every input runs `repeat` times (default 3) on the unpatched repo. Then:
  broken     a run timed out, or a generated test exited non-zero / printed no observations (a crash outside
             case(): import or set-up error)
  flaky      the runs disagree (observations; for reproduction scripts: normalised stdout + exit code)
  per expectation (generated tests):
    must_change / must_add: on_fix must be FALSE on buggy (the test reveals the problem); for must_change,
        on_buggy must be given and TRUE (it fails for the issue's reason, as the key predicted)
    must_not_break: on_fix must be TRUE on buggy (the behaviour works today)
    observation missing -> invalid
A test is kept if it is not broken / flaky and at least one expectation is valid; invalid expectations are
removed from the kept test. Reproduction scripts are kept if not broken / flaky.

  python -m desa.validity --instance-id ID [--repeat 3]
Writes desa_out/inputs/<id>/validity.json and suite_valid.json (the kept inputs, for the gold / candidate runs).
"""
import argparse
import json
import re

from desa.generate import ROOT, load_cfg, load_instance
from desa.keys import check
from desa.runner import load_suite, run_version, save

ADDR = re.compile(r"0x[0-9a-fA-F]+")


def norm_stdout(s):
    lines = [l.rstrip() for l in (s or "").splitlines() if not l.startswith("DESA_RESULT:")]
    while lines and not lines[-1]:
        lines.pop()
    return ADDR.sub("0xADDR", "\n".join(lines))


def judge_expectation(e, obs):
    fix, bug = check(e.get("on_fix"), obs, e["obs"]), check(e.get("on_buggy"), obs, e["obs"])
    if e["obs"] not in obs:
        return False, "observation missing", fix, bug
    if e["kind"] in ("must_change", "must_add"):
        if fix is not False:
            return False, "on_fix already holds on buggy (does not reveal the problem)", fix, bug
        if e["kind"] == "must_change":
            if e.get("on_buggy") is None:
                return False, "must_change without on_buggy (buggy symptom not stated)", fix, bug
            if bug is not True:
                return False, "on_buggy does not hold (fails for another reason than predicted)", fix, bug
        return True, "ok", fix, bug
    if fix is not True:
        return False, "on_fix does not hold on buggy (not working today, so not preserved)", fix, bug
    if e.get("on_buggy") is not None and bug is not True:
        return False, "on_buggy does not hold", fix, bug
    return True, "ok", fix, bug


def judge(x, rec):
    runs = rec["runs"]
    out = {"id": x["id"], "category": x.get("category"), "runs": len(runs)}
    if any(r["timed_out"] for r in runs):
        out.update(kept=False, reason="broken: timeout")
        return out
    if x.get("category") == "reproduction":
        sigs = {(r["exit_code"], norm_stdout(r["stdout"])) for r in runs}
        out.update(kept=len(sigs) == 1, reason="ok" if len(sigs) == 1 else "flaky: outputs differ between runs",
                   exit_code=runs[0]["exit_code"])
        return out
    obs = [r["observations"] for r in runs]
    if any(o is None for o in obs) or any(r["exit_code"] != 0 for r in runs):
        # case() catches the scenario's exceptions, so a non-zero exit means a crash outside it (import,
        # set-up); the helper may still have printed the observations made before the crash
        out.update(kept=False, reason="broken: crashed outside case() (exit code %s)" % runs[0]["exit_code"],
                   stderr_tail=runs[0]["stderr"][-1500:])
        return out
    if any(json.dumps(o, sort_keys=True) != json.dumps(obs[0], sort_keys=True) for o in obs):
        out.update(kept=False, reason="flaky: observations differ between runs")
        return out
    res = []
    for e in x.get("expectations") or []:
        ok, why, fix, bug = judge_expectation(e, obs[0])
        res.append({"id": e["id"], "kind": e["kind"], "valid": ok, "reason": why, "on_fix_on_buggy": fix,
                    "on_buggy": bug, "observed": obs[0].get(e["obs"], "<missing>")})
    valid = [r for r in res if r["valid"]]
    kinds = {r["kind"] for r in valid}
    cat_ok = {"bug_revealing": bool(kinds & {"must_change", "must_add"}),
              "preservation": "must_not_break" in kinds}.get(x.get("category"), True)
    out.update(kept=bool(valid), reason="ok" if valid else "no valid expectation", expectations=res,
               category_consistent=cat_ok, observations=obs[0])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--repeat", type=int)
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    iid = a.instance_id
    suite, sdir = load_suite(cfg, iid)
    repeat = a.repeat or cfg["runner"]["repeat_validity"]
    res = run_version(cfg, iid, "buggy", sdir, suite["inputs"], repeat, False, inst=load_instance(cfg, iid))
    save(cfg, iid, "buggy_validity", res)
    if res.get("error"):
        raise SystemExit(f"{iid}: {res['error']}")
    verdicts = [judge(x, res["inputs"][x["id"]]) for x in suite["inputs"]]
    kept_ids = {v["id"] for v in verdicts if v["kept"]}
    valid_exp = {v["id"]: {e["id"] for e in v.get("expectations") or [] if e["valid"]} for v in verdicts}
    kept = []
    for x in suite["inputs"]:
        if x["id"] in kept_ids:
            y = dict(x)
            y["expectations"] = [e for e in x.get("expectations") or [] if e["id"] in valid_exp[x["id"]]]
            kept.append(y)
    (sdir / "validity.json").write_text(json.dumps({"instance_id": iid, "repeat": repeat, "python": res.get("python"),
                                                    "verdicts": verdicts}, indent=1), encoding="utf-8")
    (sdir / "suite_valid.json").write_text(json.dumps(dict(suite, inputs=kept, validity="validity.json"), indent=2),
                                           encoding="utf-8")
    n_exp = sum(len(v.get("expectations") or []) for v in verdicts)
    n_valid = sum(len(s) for s in valid_exp.values())
    print(f"{iid}: kept {len(kept)}/{len(verdicts)} inputs, valid expectations {n_valid}/{n_exp}")
    for v in verdicts:
        bad = [f"{e['id']}: {e['reason']}" for e in v.get("expectations") or [] if not e["valid"]]
        print(f"  {v['id']:14s} {v.get('category') or '':20s} {'KEPT' if v['kept'] else 'DROPPED':7s} {v['reason']}"
              + (f" | invalid: {'; '.join(bad)}" if bad else ""))


if __name__ == "__main__":
    main()
