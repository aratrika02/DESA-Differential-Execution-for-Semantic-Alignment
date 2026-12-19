"""Turn per-unit scores into per-instance numbers.

Main signal (pre-registered, docs/scope_scoring_plan.md):

  scope_pair = sum(w * |gold - candidate|) / sum(w)      over all units, from J

0 = the two patches stay in the issue's scope in the same way; 1 = the most
different possible.  Also reported, never the main signal:

  scope_max_diff      largest per-unit |gold - candidate| (J)
  scope_gold/cand     weighted mean unit score per patch (J; 1 = fully in scope)
  scope_gap           scope_gold - scope_cand (signed; > 0: gold more in scope)
  order_gap_mean      mean over units of the largest difference between the two
                      orders (J's own noise)
  d_pair              the same formula from the fixed rules (variant D)
  judge_abs_mean      |average Stage 3 judge score for gold| / 2      (baseline)
  judge_flag          1 if the Stage 3 verdict is not both_aligned     (baseline)
  rule_extra_diff     |rule extra score gold - candidate|              (baseline)
  rule_cov_diff       |rule REQ covered gold - candidate|              (baseline)
"""

from __future__ import annotations

from .units import ARMS


def weighted(rows: list[dict]) -> dict:
    total = sum(r["weight"] for r in rows)
    if not total:
        return {"pair": 0.0, "max_diff": 0.0, "gold": 1.0, "candidate": 1.0}
    diffs = [abs(r["gold"] - r["candidate"]) for r in rows]
    return {"pair": sum(r["weight"] * d for r, d in zip(rows, diffs)) / total,
            "max_diff": max(diffs),
            "gold": sum(r["weight"] * r["gold"] for r in rows) / total,
            "candidate": sum(r["weight"] * r["candidate"] for r in rows) / total}


def j_rows(judged: dict) -> list[dict]:
    return [{"id": u["id"], "kind": u["kind"], "key": u["key"], "weight": u["weight"],
             **{arm: judged["scores"][u["id"]][arm] for arm in ARMS},
             "order_gap": judged["scores"][u["id"]].get("order_gap")}
            for u in judged["units"] if u["id"] in judged["scores"]]


def baselines(alignment: dict | None) -> dict:
    out = {"judge_abs_mean": None, "judge_flag": None, "judge_verdict": None,
           "rule_extra_diff": None, "rule_cov_diff": None}
    if not alignment:
        return out
    judged = alignment.get("judge") or {}
    scores = [s for s in (judged.get("scores") or {}).values() if s is not None]
    adjudicated = (judged.get("adjudication") or {}).get("score_for_gold")
    if adjudicated is not None:
        out["judge_abs_mean"] = abs(adjudicated) / 2
    elif scores:
        out["judge_abs_mean"] = abs(sum(scores) / len(scores)) / 2
    out["judge_verdict"] = alignment.get("verdict")
    out["judge_flag"] = int(alignment.get("verdict") != "both_aligned")
    rule = alignment.get("rule") or {}
    if "extra_score" in rule:
        out["rule_extra_diff"] = abs(rule["extra_score"]["gold"] - rule["extra_score"]["candidate"])
    if "covered" in rule:
        out["rule_cov_diff"] = abs(rule["covered"]["gold"] - rule["covered"]["candidate"])
    return out


def compute(judged: dict, d_scores: dict, alignment: dict | None) -> dict:
    flags = []
    if judged["status"] == "invalid":
        return {"status": "invalid", "errors": [e for r in judged["runs"] for e in r["errors"]],
                **baselines(alignment)}
    if judged["status"] == "single_order":
        flags.append("single_order")
    rows = j_rows(judged)
    j = weighted(rows)
    gaps = [r["order_gap"] for r in rows if r["order_gap"] is not None]
    d = weighted(d_scores["units"])
    overrides = sum(len(r["result"].get("overrides", [])) for r in judged["runs"] if r["valid"])
    if overrides:
        flags.append(f"untouched_overrides={overrides}")
    return {"status": "ok", "flags": flags, "units_total": len(rows),
            "scope_pair": j["pair"], "scope_max_diff": j["max_diff"],
            "scope_gold": j["gold"], "scope_cand": j["candidate"],
            "scope_gap": j["gold"] - j["candidate"],
            "order_gap_mean": sum(gaps) / len(gaps) if gaps else None,
            "d_pair": d["pair"], "d_max_diff": d["max_diff"],
            **baselines(alignment), "units": rows, "d_units": d_scores["units"]}
