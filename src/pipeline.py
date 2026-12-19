"""One instance through the system: evidence check (+ repair) -> Checker 1 -> Checker 2 -> gate -> receipt.

Gate (fail-closed):
  defer    a required file is still missing / corrupted / has a wrong hash after repair, or the chain check
           fails, or either checker is incomplete. Missing information never leads to admit.
  handoff  (to a human) any high-risk claim fails; the invariant is broken; the patch did not apply;
           the drift score >= threshold; and, if enabled in the config, the fix tests still fail or the
           reproduction output did not change.
  admit    otherwise: both checkers complete, every high-risk claim passes, the invariant holds.
"""
from __future__ import annotations

from pathlib import Path

from src import checker1, checker2
from src.common import SCHEMA_VERSION
from src.evidence import check_with_repair, problems

UNWARRANTED_CLAIMS = [
    "admit means the executed checks found no violation of the specified obligations; it does not mean the patch is correct",
    "Checker 1 verdicts are LLM grades (DeepSeek V4.1 Flash) replayed from storage; the checker verifies they are complete and grounded, not that they are right",
    "Checker 2 uses recorded SWE-bench test results and recorded reproduction runs; tests are not re-run here",
    "the invariant covers only the benchmark's PASS_TO_PASS tests, not all developer tests of the project",
    "the specification is written by an LLM from the issue text and can miss or misstate requirements",
    "no patch repair is performed; repair only restores missing or corrupted stored evidence",
    "labels used in evaluation are LLM labels, not hand-checked",
]


def decide(c1: dict, c2: dict, cfg: dict) -> tuple[str, list[str]]:
    g = cfg["gate"]
    reasons = []
    if c1["failed_claims"]["high"]:
        reasons.append(f"high-risk claim(s) failed: {', '.join(c1['failed_claims']['high'])}")
    if not c2["invariant"]["holds"]:
        reasons.append(f"invariant broken: {len(c2['invariant']['counterexamples'])} PASS_TO_PASS test(s) fail")
    if not c2["report"]["patch_applied"]:
        reasons.append("patch did not apply")
    if c1["drift_score"] >= cfg["thresholds"]["drift_score"]:
        reasons.append(f"drift score {c1['drift_score']} >= {cfg['thresholds']['drift_score']}")
    if g["fix_tests_fail"] == "handoff" and not c2["fix_tests_pass"]:
        reasons.append(f"{len(c2['report']['fail_to_pass']['failed'])} FAIL_TO_PASS test(s) still fail")
    if g["no_fix_observed"] == "handoff" and not c2["reproduction"]["fix_observed"]:
        reasons.append("reproduction output did not change after the patch")
    return ("handoff", reasons) if reasons else ("admit", ["all checks passed"])


def run_instance(inst_dir: Path, instance_id: str, expected: dict, store: Path, cfg: dict) -> dict:
    records, data, repair = check_with_repair(inst_dir, instance_id, expected, store, cfg["repair"]["max_attempts"])
    rec = {"schema_version": SCHEMA_VERSION, "instance_id": instance_id,
           "config": {"path": cfg["_path"], "sha256": cfg["_sha256"], "thresholds": cfg["thresholds"],
                      "quote_match": cfg["quote_match"], "gate": cfg["gate"]},
           "evidence": records, "repair": repair}
    bad = problems(records)
    if bad:
        rec.update(action="defer",
                   reasons=[f"evidence {r['role']}: {r['status']} ({'; '.join(r['detail'])})" for r in bad],
                   checker1={"status": "not_run"}, checker2={"status": "not_run"}, claims=[])
    else:
        sha = {r["role"]: r["sha256"] for r in records if r["role"] != "chain"}
        c1 = checker1.run(data, sha, cfg)
        c2 = checker2.run(data, instance_id)
        claims = c1.pop("claims")
        rec.update(checker1=c1, checker2=c2, claims=claims)
        if c1["status"] != "complete" or c2["status"] != "complete":
            reasons = [f"checker 1 incomplete: {p}" for p in c1["problems"]] + \
                      [f"checker 2 incomplete: {p}" for p in c2["problems"]]
            rec.update(action="defer", reasons=reasons)
        else:
            action, reasons = decide(c1, c2, cfg)
            rec.update(action=action, reasons=reasons)
    rec["unwarranted_claims"] = UNWARRANTED_CLAIMS
    order = ["schema_version", "instance_id", "action", "reasons", "config", "evidence", "repair",
             "checker1", "checker2", "claims", "unwarranted_claims"]
    return {k: rec[k] for k in order}
