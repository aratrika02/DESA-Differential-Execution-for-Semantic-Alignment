"""Step 5: unmask the two anonymous grades and compute the drift signals.

Runs only on Step 4-checked grades. key.json is read here and nowhere earlier.

Signals (docs/intent_scoring_plan.md, Step 5):
  intent_disagreement   (sum w|g-c| + sum_AMB w*[differ]) / (sum w + sum_AMB w)   MAIN
  disagreement_no_amb   sum w|g-c| / sum w                                    sensitivity
  intent_gap            |G - C|, G/C = weighted mean item score of each patch
  signed_gap            G - C (positive: candidate scores lower)
  holistic_gap          |gold overall - candidate overall|                    sanity check
  ordinal_baseline      |r_g - r_c| from the old per-patch ratings            baseline
  old_verdict_flag      1 if the old verdict was gold_more_aligned, else 0    baseline
"""

from __future__ import annotations

RATING = {"aligned": 1.0, "partially_aligned": 0.5, "not_aligned": 0.0, "uncertain": 0.5}


def amb_differ(a: str, b: str) -> int:
    """Same option or both unclear: agree. Otherwise (incl. one unclear): differ."""
    return 0 if a == b else 1


def check_inputs(spec: dict, grades: dict, alignment: dict | None) -> list[str]:
    """Problems that make the comparison invalid or stale."""
    problems = []
    for arm, grade in grades.items():
        if grade.get("status") != "ok":
            problems.append(f"grade {arm} is not ok")
            continue
        if grade["inputs"]["spec_sha256"] != spec["spec_sha256"]:
            problems.append(f"grade {arm} was made from a different checklist")
        if grade.get("variant") != grades["A"].get("variant"):
            problems.append("grades A and B come from different runs")
    if grades["A"].get("prompt_version") != grades["B"].get("prompt_version"):
        problems.append("grades A and B use different grading prompts")
    if alignment is not None:
        for arm in "AB":
            want = alignment["inputs"][f"intent_{arm.lower()}_sha256"]
            if grades[arm]["inputs"]["intent_sha256"] != want:
                problems.append(f"grade {arm} graded a different intent than the old verdict used")
    return problems


def compute(spec: dict, grades: dict, key: dict, alignment: dict | None = None) -> dict:
    """Unmask and compute every signal for one instance."""
    problems = check_inputs(spec, grades, alignment)
    if problems:
        return {"status": "invalid", "errors": problems}
    if {key.get("A"), key.get("B")} != {"gold", "candidate"}:
        return {"status": "invalid", "errors": ["key.json does not map A/B to gold/candidate"]}
    arm_of = {key["A"]: "A", key["B"]: "B"}
    gold, cand = grades[arm_of["gold"]], grades[arm_of["candidate"]]

    g_items = {i["id"]: i for i in gold["items"]}
    c_items = {i["id"]: i for i in cand["items"]}
    g_amb = {i["id"]: i for i in gold["ambiguities"]}
    c_amb = {i["id"]: i for i in cand["ambiguities"]}

    rows, weight, diff_sum, g_sum, c_sum = [], 0.0, 0.0, 0.0, 0.0
    for item in spec["items"]:
        if item["type"] == "AMB":
            continue
        g, c, w = g_items[item["id"]], c_items[item["id"]], item["weight"]
        weight += w
        diff_sum += w * abs(g["score"] - c["score"])
        g_sum += w * g["score"]
        c_sum += w * c["score"]
        rows.append({"id": item["id"], "type": item["type"], "expects": item["expects"],
                     "weight": w, "gold": g["score"], "candidate": c["score"],
                     "gold_basis": g["basis"], "candidate_basis": c["basis"],
                     "gold_flags": g["flags"], "candidate_flags": c["flags"]})
    amb_rows, amb_weight, amb_sum = [], 0.0, 0.0
    for item in spec["items"]:
        if item["type"] != "AMB":
            continue
        g, c, w = g_amb[item["id"]]["choice"], c_amb[item["id"]]["choice"], item["weight"]
        differ = amb_differ(g, c)
        amb_weight += w
        amb_sum += w * differ
        amb_rows.append({"id": item["id"], "weight": w, "gold": g, "candidate": c,
                         "differ": differ})

    G = g_sum / weight if weight else None
    C = c_sum / weight if weight else None
    total = weight + amb_weight
    signals = {
        "gold_intent_score": G,
        "cand_intent_score": C,
        "intent_disagreement": (diff_sum + amb_sum) / total if total else None,
        "disagreement_no_amb": diff_sum / weight if weight else None,
        "intent_gap": abs(G - C) if weight else None,
        "signed_gap": (G - C) if weight else None,
        "holistic_gap": abs(gold["overall"]["score"] - cand["overall"]["score"]),
        "gold_overall": gold["overall"]["score"],
        "cand_overall": cand["overall"]["score"],
    }
    baselines = {"ordinal_baseline": None, "old_verdict": None, "old_verdict_flag": None}
    if alignment is not None:
        comp = alignment["comparison"]
        baselines = {
            "ordinal_baseline": abs(RATING[comp["gold"]["alignment"]]
                                    - RATING[comp["candidate"]["alignment"]]),
            "old_verdict": comp["verdict"],
            "old_verdict_flag": int(comp["verdict"] == "gold_more_aligned"),
        }
    flags = sorted({f"{who}:{f}" for who, grade in (("gold", gold), ("candidate", cand))
                    for f in grade["flags"]})
    return {
        "status": "ok",
        "errors": [],
        "roles": {"gold": arm_of["gold"], "candidate": arm_of["candidate"]},
        **signals,
        **baselines,
        "items_scored": len(rows),
        "amb_items": len(amb_rows),
        "items_not_mentioned_gold": gold["counts"]["not_mentioned"],
        "items_not_mentioned_cand": cand["counts"]["not_mentioned"],
        "items_untouched_gold": gold["counts"]["untouched"],
        "items_untouched_cand": cand["counts"]["untouched"],
        "low_coverage": bool(gold["low_coverage"] or cand["low_coverage"]),
        "flags": flags,
        "items": rows,
        "ambiguities": amb_rows,
        "inputs": {"spec_sha256": spec["spec_sha256"],
                   "spec_prompt_version": spec["prompt_version"],
                   "grade_prompt_version": gold["prompt_version"],
                   "gold_intent_sha256": gold["inputs"]["intent_sha256"],
                   "cand_intent_sha256": cand["inputs"]["intent_sha256"],
                   "grade_variant": gold.get("variant")},
    }
