"""Checker 1: spec-obligation checker (replays the saved Experiment 4b DeepSeek grades; no LLM call).

Builds typed claims with provenance and risk tiers, checks with plain code that the grades are complete and
grounded, then reads each claim's verdict from the grade.

Claims and risk tiers:
  postcondition, basis "explicit"  -> high      (what the fix must do, stated in the issue)
  postcondition, basis "inferred"  -> medium    (what the fix must do, inferred by the spec writer)
  invariant                        -> high      (existing behaviour that must not change)
  uncovered changed behaviour      -> low       (a change the patch makes that no spec item covers)
Preconditions are not claims: each postcondition carries the preconditions it applies under ("given").

Complete only if: every postcondition and invariant has exactly one grade; no grade names an unknown item;
every uncovered behaviour has a harm probability; every evidence id a grade cites exists (behaviour ids,
reproduction runs R1..Rn, PATCH); every spec quote appears in the issue text (config quote_match);
the stored drift score equals the maximum of the grades.
Verdict: a claim fails when p_violated (or p_unrequested_harm) >= threshold.
"""
from __future__ import annotations

from src.common import quote_in_text


def run(data: dict, sha: dict, cfg: dict) -> dict:
    spec, beh, rerun, grades = data["spec"], data["behaviors"], data["rerun"], data["grades"]
    issue = data["issue"]["problem_statement"]
    t_claim = cfg["thresholds"]["p_violated"]
    t_harm = cfg["thresholds"]["unrequested_harm"]
    problems: list[str] = []

    pres = {p["id"]: p["statement"] for p in spec["preconditions"]}
    for k in ("preconditions", "postconditions", "invariants"):
        for it in spec[k]:
            if not quote_in_text(it["issue_quote"], issue, cfg["quote_match"]):
                problems.append(f"{it['id']}: issue_quote not found in the issue text")

    ev_ids = {b["id"] for b in beh["behaviors"]} | {f"R{n}" for n in range(1, len(rerun["observation_pairs"]) + 1)} | {"PATCH"}
    by_item: dict[str, list[dict]] = {}
    for g in grades["grades"]:
        by_item.setdefault(g["item_id"], []).append(g)
        unknown = [x for x in g.get("evidence_ids", []) if x not in ev_ids]
        if unknown:
            problems.append(f"{g['item_id']}: grade cites unknown evidence {unknown}")

    graded = [(it, "postcondition") for it in spec["postconditions"]] + [(it, "invariant") for it in spec["invariants"]]
    known = {it["id"] for it, _ in graded}
    for item_id in by_item:
        if item_id not in known:
            problems.append(f"grade for unknown item {item_id}")

    claims = []
    for it, typ in graded:
        gs = by_item.get(it["id"], [])
        if len(gs) != 1:
            problems.append(f"{it['id']}: {len(gs)} grades (need exactly 1)")
        g = gs[0] if len(gs) == 1 else None
        tier = "high" if typ == "invariant" or it.get("basis") == "explicit" else "medium"
        claims.append({
            "claim_id": it["id"], "type": typ, "risk_tier": tier, "statement": it["statement"],
            "given": [{"id": p, "statement": pres.get(p)} for p in it.get("given", [])],
            "provenance": {"issue_quote": it["issue_quote"], "basis": it.get("basis"),
                           "spec_evidence_ids": it.get("evidence_ids", []),
                           "source": "issue_spec.json", "source_sha256": sha["spec"]},
            "check": {"measure": "p_violated", "value": g["p_violated"] if g else None, "threshold": t_claim,
                      "verdict": ("fail" if g["p_violated"] >= t_claim else "pass") if g else "not_graded",
                      "reason": g.get("reason") if g else None, "evidence_ids": g.get("evidence_ids", []) if g else [],
                      "source": "grades_deepseek.json", "source_sha256": sha["grades"]},
        })

    behaviors = {b["id"]: b for b in beh["behaviors"]}
    for o in grades["other_behaviors"]:
        if o["behavior_id"] not in behaviors:
            problems.append(f"other_behaviors names unknown behaviour {o['behavior_id']}")
            continue
        if o.get("covered_by"):
            continue
        h = o.get("p_unrequested_harm")
        if h is None:
            problems.append(f"{o['behavior_id']}: uncovered behaviour without a harm probability")
        b = behaviors[o["behavior_id"]]
        claims.append({
            "claim_id": o["behavior_id"], "type": "uncovered_behavior", "risk_tier": "low",
            "statement": f"{b.get('condition', '')} -> {b.get('effect', '')}".strip(),
            "given": [],
            "provenance": {"issue_quote": None, "basis": b.get("certainty"),
                           "spec_evidence_ids": b.get("evidence_ids", []),
                           "source": "patch_behaviors.json", "source_sha256": sha["behaviors"]},
            "check": {"measure": "p_unrequested_harm", "value": h, "threshold": t_harm,
                      "verdict": ("fail" if h >= t_harm else "pass") if h is not None else "not_graded",
                      "reason": o.get("reason"), "evidence_ids": [],
                      "source": "grades_deepseek.json", "source_sha256": sha["grades"]},
        })

    values = [c["check"]["value"] for c in claims if c["check"]["value"] is not None]
    score = max(values) if values else None
    stored = grades["scores"]["main"]
    if score is None or abs(score - stored) > 1e-9:
        problems.append(f"drift score {score} does not equal stored scores.main {stored}")
    failed = {t: [c["claim_id"] for c in claims if c["risk_tier"] == t and c["check"]["verdict"] == "fail"]
              for t in ("high", "medium", "low")}
    return {"name": "spec_obligation_checker", "status": "incomplete" if problems else "complete",
            "problems": problems, "drift_score": score, "stored_drift_score": stored,
            "failed_claims": failed, "n_claims": len(claims), "claims": claims}
