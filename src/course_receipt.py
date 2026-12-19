"""Build the course-schema receipt (utilities/verification/schema.py, schema "1.0") from the gate's detailed receipts.

One "run key" per decision: <instance_id> for a baseline run, <instance_id>__<injection> for an injection run.
The course validator checks fail-closed rules across a whole receipt (an unavailable checker anywhere plus an "act" gate
anywhere is invalid), so each decision gets its own receipt (build([r])); build(many) merges several decisions and is
only valid when none of them was deferred.
Per run key:
  observations    the 6 evidence files: source "<key>:<role>", payload_ref, provenance (sha256, status, origin)
  claims          "<key>:patch"  statistical (deferred if the gate deferred): the patch preserves the issue's intended
                                 behaviour; confidence = 1 - drift score; risk high
                  "<key>:<id>"   protocol for postconditions / invariants, observational for uncovered behaviours;
                                 confidence = 1 - p_violated (or 1 - p_unrequested_harm); the claim's own risk tier
                  "<key>:INV-tests" protocol: previously passing PASS_TO_PASS tests still pass; risk high
  checker_results "<key>:evidence" (deterministic), "<key>:checker1" (deterministic completeness and grounding),
                  "<key>:checker1:<id>" (statistical, replayed LLM grade), "<key>:drift_score" (statistical),
                  "<key>:checker2:invariant", ":fix_tests", ":reproduction" (deterministic);
                  unavailable = true when the checker could not run
  obligations     claim -> checker, required
  warrants        one per patch claim: supports / excludes (unwarranted claims) / calibration (ECE) / assumptions
  action_gates    "repair" when evidence was restored, then the decision: admit -> act, defer -> defer,
                  handoff -> hand_off
"""
from __future__ import annotations

from src.common import ROLES

SCHEMA = "1.0"
MODALITY = {"issue": "issue_text", "spec": "llm_issue_specification", "behaviors": "llm_patch_behaviors",
            "rerun": "reproduction_execution", "grades": "llm_grades", "report": "swe_bench_test_report"}
OUTCOME = {"admit": "act", "defer": "defer", "handoff": "hand_off"}


def _key(r: dict) -> str:
    inj = r["run"]["injection"]
    return r["instance_id"] + (f"__{inj['name']}" if inj else "")


def run_key(r: dict) -> str:
    return _key(r)


def build(gate_receipts: list[dict], cfg: dict, manifest: dict, manifest_sha: str, calib: dict,
          unwarranted: list[str], versions: dict) -> dict:
    obs, claims, obls, checks, warrants, gates, failures = [], [], [], [], [], [], []
    for r in gate_receipts:
        k, iid = _key(r), r["instance_id"]
        inj = r["run"]["injection"]
        if inj:
            failures.append(f"{k}: {inj['name']} on {inj['role']} (expected: {inj['expected']}; "
                            f"applicable: {inj['applicable']}; outcome correct: {inj['outcome']['correct']})")
        ev = {e["role"]: e for e in r["evidence"]}
        sources = []
        for role, fname in ROLES.items():
            e = ev[role]
            src = f"{k}:{role}"
            sources.append(src)
            obs.append({"source": src, "modality": MODALITY[role], "timestamp": manifest["created"],
                        "payload_ref": f"experiments/inputs/{iid}/{fname}",
                        "provenance": {"sha256": e["sha256"], "expected_sha256": e["expected_sha256"],
                                       "status": e["status"], "detail": e["detail"],
                                       "origin": manifest["instances"][iid][role]["source"],
                                       "copy": "temporary copy with an injected failure" if inj else "replayed input"}})

        action = r["action"]
        c1, c2 = r["checker1"], r["checker2"]
        ran = c1.get("status") not in (None, "not_run")
        score = c1.get("drift_score") if ran else None
        pc = f"{k}:patch"
        claims.append({"claim_id": pc, "claim_type": "deferred" if action == "defer" else "statistical",
                       "statement": (f"The candidate patch for {iid} preserves the behaviour the issue asks for "
                                     f"(drift score {score}, threshold {cfg['thresholds']['drift_score']})"
                                     if action != "defer" else
                                     f"No decision on the candidate patch for {iid}: " + "; ".join(r["reasons"])),
                       "confidence": round(1 - score, 6) if score is not None else None,
                       "evidence_ids": sources, "risk_tier": "high"})

        def check(cid, kind, passed, message, scope, unavailable=False):
            checks.append({"checker_id": cid, "checker_kind": kind, "passed": bool(passed), "message": message,
                           "scope": scope, "unavailable": unavailable})

        def obligation(claim_id, checker_id, desc):
            obls.append({"obligation_id": f"{claim_id}->{checker_id}", "claim_id": claim_id,
                         "checker_id": checker_id, "description": desc, "required": True})

        bad = [e for e in r["evidence"] if e["status"] not in ("ok", "not_checked")]
        check(f"{k}:evidence", "deterministic", not bad,
              "all evidence present, readable, hash-matched and chained" if not bad else
              "; ".join(f"{e['role']}: {e['status']}" for e in bad), "6 evidence files + grades chain check")
        obligation(pc, f"{k}:evidence", "evidence files are present, readable and match the manifest hashes")

        check(f"{k}:checker1", "deterministic", ran and c1.get("status") == "complete",
              "complete" if ran and c1.get("status") == "complete" else
              ("; ".join(c1.get("problems", [])) or "not run: evidence not ok"),
              "every claim graded once, quotes in issue, cited evidence exists, score recomputes", unavailable=not ran)
        obligation(pc, f"{k}:checker1", "Checker 1 completeness and grounding checks pass")

        check(f"{k}:drift_score", "statistical", ran and score is not None and score < cfg["thresholds"]["drift_score"],
              f"drift score {score}" if ran else "not run", "max over claim violation / harm probabilities",
              unavailable=not ran)
        obligation(pc, f"{k}:drift_score", f"drift score below {cfg['thresholds']['drift_score']}")

        c2ran = c2.get("status") not in (None, "not_run")
        inv = c2.get("invariant", {})
        check(f"{k}:checker2:invariant", "deterministic", c2ran and inv.get("holds") is True,
              ("holds" if inv.get("holds") else f"{len(inv.get('counterexamples', []))} PASS_TO_PASS test(s) fail: "
               + "; ".join(inv.get("counterexamples", [])[:5])) if c2ran else "not run",
              "SWE-bench report PASS_TO_PASS", unavailable=not c2ran)
        ic = f"{k}:INV-tests"
        claims.append({"claim_id": ic, "claim_type": "protocol",
                       "statement": "Benchmark tests that passed before the patch (PASS_TO_PASS) still pass",
                       "confidence": None, "evidence_ids": [f"{k}:report"], "risk_tier": "high"})
        obligation(ic, f"{k}:checker2:invariant", "invariant: no PASS_TO_PASS failure")
        obligation(pc, f"{k}:checker2:invariant", "invariant: no PASS_TO_PASS failure")
        if cfg["gate"]["fix_tests_fail"] == "handoff":
            check(f"{k}:checker2:fix_tests", "deterministic", c2ran and c2.get("fix_tests_pass") is True,
                  ("FAIL_TO_PASS tests pass" if c2.get("fix_tests_pass") else
                   f"{len(c2.get('report', {}).get('fail_to_pass', {}).get('failed', []))} FAIL_TO_PASS test(s) still fail")
                  if c2ran else "not run", "SWE-bench report FAIL_TO_PASS", unavailable=not c2ran)
            obligation(pc, f"{k}:checker2:fix_tests", "fix tests (FAIL_TO_PASS) pass")
        if cfg["gate"]["no_fix_observed"] == "handoff":
            fo = c2.get("reproduction", {}).get("fix_observed")
            check(f"{k}:checker2:reproduction", "deterministic", c2ran and fo is True,
                  ("reproduction output changed after the patch" if fo else "reproduction output unchanged")
                  if c2ran else "not run", "recorded reproduction runs before/after", unavailable=not c2ran)
            obligation(pc, f"{k}:checker2:reproduction", "reproduction output changes after the patch")

        for c in r["claims"]:
            cid = f"{k}:{c['claim_id']}"
            v = c["check"]["value"]
            claims.append({"claim_id": cid,
                           "claim_type": "observational" if c["type"] == "uncovered_behavior" else "protocol",
                           "statement": c["statement"],
                           "confidence": round(1 - v, 6) if v is not None else None,
                           "evidence_ids": [f"{k}:grades"] + ([f"{k}:behaviors"] if c["type"] == "uncovered_behavior"
                                                              else [f"{k}:spec"]),
                           "risk_tier": c["risk_tier"]})
            ck = f"{k}:checker1:{c['claim_id']}"
            check(ck, "statistical", c["check"]["verdict"] == "pass",
                  f"{c['check']['measure']} {v} (threshold {c['check']['threshold']}): {c['check']['reason']}",
                  "replayed DeepSeek V4.1 Flash grade", unavailable=c["check"]["verdict"] == "not_graded")
            obligation(cid, ck, f"{c['check']['measure']} below {c['check']['threshold']}")

        warrants.append({"claim_id": pc,
                         "supports": {"admit": "admitting this patch: the executed checks found no violation of the stated obligations",
                                      "handoff": "handing this patch to a human reviewer for the listed reasons",
                                      "defer": "deferring: the evidence or a checker was incomplete"}[action],
                         "excludes": "; ".join(unwarranted),
                         "calibration": calib["ece"],
                         "assumptions": [f"calibration = ECE ({calib['bins']} bins) of the drift score against the "
                                         f"report labels (Astra; owner override for pydata__xarray-6938) on the {calib['n']} instances in experiments/inputs "
                                         f"(Brier {calib['brier']}); measured on the same instances, not held out",
                                         "the issue-derived specification states the intended behaviour",
                                         "recorded test results and reproduction runs match a fresh execution"]})
        hist = [s for h in r["repair"]["history"] for s in h["steps"]]
        if hist:
            gates.append({"claim_id": pc, "risk_tier": "high", "outcome": "repair",
                          "reason": "; ".join(f"{s['role']}: {s['problem']} -> {s['action']}" for s in hist),
                          "obligations_met": False, "fail_closed": True})
        gates.append({"claim_id": pc, "risk_tier": "high", "outcome": OUTCOME[action],
                      "reason": "; ".join(r["reasons"]), "obligations_met": action == "admit", "fail_closed": True})

    rid = _key(gate_receipts[0]) if len(gate_receipts) == 1 else cfg["name"]
    return {"run_id": f"sdsl-gate-{cfg['name']}-{manifest_sha[:12]}-{rid}" if len(gate_receipts) == 1
            else f"sdsl-gate-{cfg['name']}-{manifest_sha[:12]}", "assignment": "project", "environment": "cpu",
            "observations": obs, "claims": claims, "obligations": obls, "checker_results": checks,
            "warrants": warrants, "action_gates": gates, "outcome": None,
            "versions": {"schema": SCHEMA, **versions}, "failures_injected": failures}
