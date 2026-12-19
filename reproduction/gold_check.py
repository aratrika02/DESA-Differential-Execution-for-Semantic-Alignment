"""Grader-side check of a reproduction script (2026-12-12): run the checked reproduce.py on the buggy code and
on the GOLD patch, in one Modal sandbox. A good reproduction prints BUG_REPRODUCED on buggy and
BUG_NOT_REPRODUCED on gold. Uses the gold patch, so it is for evaluating the reproducer only: its result is
never shown to any agent.

Verdict per instance:
  good              buggy: BUG_REPRODUCED every run; gold: BUG_NOT_REPRODUCED every run, exit 0
  still_reproduces_on_gold  gold also prints BUG_REPRODUCED: a loose marker, OR the script follows the issue
                    where the gold fix is narrower / different / incomplete (see the review labels)
  breaks_on_gold    gold: crash or no marker (the script depends on buggy internals, or the fix changes an API it uses)
  not_reproduced    buggy: not BUG_REPRODUCED every run (should not happen after the agent's own check)
  mixed             runs disagree
  gold_not_applied  the gold patch did not apply

  python -m reproduction.gold_check --ids django__django-14434 ... [--runs 3]
Reads repro_out/<id>/<latest>/reproduce.py; writes gold_check.json next to it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from desa.runner import apply_patch

from .agent import run_script
from .cli import ROOT, load_cfg, load_instance


def latest_run(out_root: Path, iid: str) -> Path:
    base = out_root / iid
    return base / (base / "latest.txt").read_text(encoding="utf-8").strip()


def verdict(buggy: list, gold: list, applied: bool) -> str:
    if not applied:
        return "gold_not_applied"
    if not all(r["marker"] == "BUG_REPRODUCED" and r["exit_code"] == 0 for r in buggy):
        return "not_reproduced" if all(r["marker"] != "BUG_REPRODUCED" for r in buggy) else "mixed"
    gm = {(r["marker"], r["exit_code"]) for r in gold}
    if gm == {("BUG_NOT_REPRODUCED", 0)}:
        return "good"
    if all(r["marker"] == "BUG_REPRODUCED" for r in gold):
        return "still_reproduces_on_gold"
    if all(r["marker"] is None for r in gold):
        return "breaks_on_gold"
    return "mixed"


def check_instance(cfg, iid: str, n: int, make_executor=None, run_dir: Path = None) -> dict:
    inst = load_instance(cfg, iid)
    gold_patch = json.loads(next(l for l in open(ROOT / cfg["paths"]["dataset"], encoding="utf-8")
                                 if json.loads(l)["instance_id"] == iid))["patch"] if make_executor is None else None
    run_dir = run_dir or latest_run(ROOT / cfg["paths"]["out"], iid)
    src = (run_dir / "reproduce.py").read_text(encoding="utf-8")
    if make_executor is None:
        from code_analysis.executor import ModalExecutor
        ex = ModalExecutor(iid, cfg["sandbox"], inst["base_commit"])
    else:
        ex, gold_patch = make_executor()
    try:
        hist = ex.prepare_history()
        if hist["problems"]:
            return {"instance_id": iid, "error": f"git history not clean: {hist['problems']}"}
        ex.run(f"mkdir -p {ex.repro_dir}")
        t = int(cfg["check"]["timeout_seconds"])
        _, buggy = run_script(ex, src, n, t)
        ap = apply_patch(ex, gold_patch)
        gold = run_script(ex, src, n, t)[1] if ap["applied"] else []
    finally:
        ex.close()
    res = {"instance_id": iid, "run_dir": str(run_dir), "verdict": verdict(buggy, gold, ap["applied"]),
           "gold_patch_applied": ap, "buggy": buggy, "gold": gold,
           "note": "grader-side: uses the gold patch; never shown to an agent"}
    (run_dir / "gold_check.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reproduction.gold_check")
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    for iid in a.ids:
        rd = latest_run(ROOT / cfg["paths"]["out"], iid)
        if not (rd / "reproduce.py").exists():
            st = json.loads((rd / "reproduction.json").read_text(encoding="utf-8")).get("status")
            print(f"{iid}: no_script (latest run {rd.name}, reproduction status {st}): nothing to check")
            continue
        try:
            r = check_instance(cfg, iid, a.runs)
        except Exception as e:                       # keep going with the other instances
            print(f"{iid}: ERROR {type(e).__name__}: {e}")
            continue
        if "error" in r:
            print(f"{iid}: ERROR {r['error']}")
            continue
        g = r["gold"][0] if r["gold"] else {}
        print(f"{iid}: {r['verdict']}  buggy={[x['marker'] for x in r['buggy']]}  "
              f"gold={[x['marker'] for x in r['gold']]} (exit {g.get('exit_code')}, last line {g.get('last_line', '')[:80]!r})")


if __name__ == "__main__":
    sys.exit(main())
