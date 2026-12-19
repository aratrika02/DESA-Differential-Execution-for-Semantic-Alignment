"""Checker 2: benchmark-test and reproduction checker (recorded evidence, no LLM; independent of Checker 1).

A. SWE-bench evaluation report (report.json):
     patch applied; FAIL_TO_PASS failures (fix tests that still fail);
     INVARIANT: no PASS_TO_PASS failure (benchmark tests that passed before the patch still pass);
     the failing test names are recorded as counterexamples.
B. Reproduction rerun (reproduction_rerun.json): for each recorded command, compare exit code, stdout and stderr
   before and after the patch; "fix observed" if at least one command's output changed.
Complete only if the report has an entry for the instance and at least one reproduction command has both runs.
"""
from __future__ import annotations


def run(data: dict, instance_id: str) -> dict:
    problems: list[str] = []
    rep = data["report"][instance_id]
    ts = rep["tests_status"]
    f2p_fail = list(ts["FAIL_TO_PASS"]["failure"])
    p2p_fail = list(ts["PASS_TO_PASS"]["failure"])

    pairs = data["rerun"]["observation_pairs"]
    runs = []
    for n, p in enumerate(pairs, 1):
        b, a = p.get("before"), p.get("after")
        if not (isinstance(b, dict) and isinstance(a, dict) and "exit_code" in b and "exit_code" in a):
            runs.append({"run_id": f"R{n}", "complete": False})
            continue
        changed = any(b.get(k) != a.get(k) for k in ("exit_code", "stdout", "stderr"))
        runs.append({"run_id": f"R{n}", "complete": True, "command": p.get("command"),
                     "exit_code_before": b["exit_code"], "exit_code_after": a["exit_code"], "output_changed": changed})
    done = [r for r in runs if r["complete"]]
    if not done:
        problems.append("no reproduction command with both a before and an after run")

    return {"name": "benchmark_and_reproduction_checker", "status": "incomplete" if problems else "complete",
            "problems": problems,
            "report": {"patch_applied": rep["patch_successfully_applied"], "resolved": rep["resolved"],
                       "fail_to_pass": {"passed": len(ts["FAIL_TO_PASS"]["success"]), "failed": f2p_fail},
                       "pass_to_pass": {"passed": len(ts["PASS_TO_PASS"]["success"]), "failed": p2p_fail}},
            "invariant": {"name": "previously passing benchmark tests (PASS_TO_PASS) still pass",
                          "holds": not p2p_fail, "counterexamples": p2p_fail},
            "fix_tests_pass": not f2p_fail,
            "reproduction": {"runs": runs, "fix_observed": any(r.get("output_changed") for r in done)}}
