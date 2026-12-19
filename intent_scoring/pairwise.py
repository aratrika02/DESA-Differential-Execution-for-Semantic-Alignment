"""Option B: one anonymous call grades BOTH patches behavior by behavior.

Behaviors = the frozen checklist's scored items + NEW behaviors that an intent
says its patch changes (previously working behavior; "keep" for both patches,
weight 1). A NEW behavior needs a verbatim evidence quote from the intent that
reveals it; if the quote cannot be grounded even after repair, the behavior is
dropped and logged, so the judge cannot invent checks from outside knowledge.

Each arm's grades then go through the same Step 4 code as single-patch grading
(silence rules, gap rule, quotes, evidence IDs, AMB choices). Nothing here
reads key.json; compute_pair (unmasking) is the only function that takes it.
"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Callable

from intent_comparison.transport import extract_json

from .grade import LIST_FIELDS, check_grade, validate_grade
from .pairwise_prompt import (
    MAX_NEW, PAIR_QUOTE_SYSTEM, PAIR_QUOTE_VERSION, PAIR_REPAIR_VERSION, PAIR_SYSTEM,
    PAIR_VERSION, build_pair_prompt, build_pair_quote_prompt, build_pair_repair_prompt,
)
from .score import RATING, amb_differ
from .spec import Reply, grounded, sha256

NEW_ID = re.compile(r"^NEW-[1-9][0-9]*$")
SOURCES = {"intent_a": "A", "intent_b": "B"}


def normalise_pair(raw: object, items: list[dict]) -> tuple[object, list[str]]:
    """Format slips only: null list fields -> [], AMB duplicated under behaviors
    dropped, and ambiguity entries for AMB items the checklist does not have
    (e.g. the schema's example AMB-1 filled in for a checklist without AMB items)
    dropped. None of these changes a score."""
    if not isinstance(raw, dict) or not isinstance(raw.get("behaviors"), list):
        return raw, []
    amb = {i["id"] for i in items if i["type"] == "AMB"}
    notes = []
    if isinstance(raw.get("ambiguities"), list):
        keep_amb = []
        for entry in raw["ambiguities"]:
            if isinstance(entry, dict) and entry.get("id") not in amb:
                notes.append(f"dropped ambiguity {entry.get('id')!r}: not an AMB item in the checklist")
                continue
            keep_amb.append(entry)
        raw = {**raw, "ambiguities": keep_amb}
    listed = {e.get("id") for e in raw.get("ambiguities") or [] if isinstance(e, dict)}
    kept = []
    for beh in raw["behaviors"]:
        if isinstance(beh, dict) and beh.get("id") in amb and beh.get("id") in listed:
            notes.append(f"dropped duplicate {beh['id']} from behaviors")
            continue
        if isinstance(beh, dict):
            beh = dict(beh)
            for arm in "AB":
                if isinstance(beh.get(arm), dict):
                    empty = [f for f in LIST_FIELDS if beh[arm].get(f) is None]
                    if empty:
                        beh[arm] = {**beh[arm], **{f: [] for f in empty}}
                        notes.append(f"{beh.get('id')} {arm}: {', '.join(empty)} read as []")
        kept.append(beh)
    return {**raw, "behaviors": kept}, notes


def _new_spec(beh: dict) -> dict:
    return {"id": beh["id"], "type": "NEW", "expects": "keep", "weight": 1,
            "statement": beh.get("statement", ""), "source": beh.get("source")}


def arm_view(raw: dict, arm: str) -> dict:
    """One arm's answer in the single-patch grade format (for Step 4 code)."""
    items = [{"id": b["id"], **b[arm]} for b in raw["behaviors"] if isinstance(b.get(arm), dict)]
    key = arm.lower()
    ambs = [{"id": a.get("id"), "choice": a.get(f"choice_{key}"),
             "intent_quote": a.get(f"quote_{key}", "") or ""}
            for a in raw.get("ambiguities") or [] if isinstance(a, dict)]
    overall = (raw.get("overall") or {}).get(arm)
    return {"items": items, "ambiguities": ambs, "overall": overall}


def validate_pair(raw: object, items: list[dict]) -> list[str]:
    if not isinstance(raw, dict) or not isinstance(raw.get("behaviors"), list):
        return ["response must be a JSON object with a 'behaviors' list"]
    errors, new_ids = [], []
    for beh in raw["behaviors"]:
        if not isinstance(beh, dict):
            errors.append("every behavior must be an object")
            continue
        bid = beh.get("id")
        if isinstance(bid, str) and NEW_ID.match(bid):
            new_ids.append(bid)
            if beh.get("source") not in SOURCES:
                errors.append(f"{bid}: source must be intent_a or intent_b")
            if not isinstance(beh.get("statement"), str) or not beh["statement"].strip():
                errors.append(f"{bid}: statement is empty")
            if not isinstance(beh.get("evidence_quote"), str):
                errors.append(f"{bid}: evidence_quote must be a string")
        for arm in "AB":
            if not isinstance(beh.get(arm), dict):
                errors.append(f"{bid}: missing grades for patch {arm}")
    if len(set(new_ids)) != len(new_ids):
        errors.append("NEW behavior ids must be unique")
    if len(new_ids) > MAX_NEW:
        errors.append(f"{len(new_ids)} NEW behaviors; the maximum is {MAX_NEW}")
    if errors:
        return errors
    spec_ext = items + [_new_spec(b) for b in raw["behaviors"] if b["id"] in new_ids]
    if not isinstance(raw.get("overall"), dict):
        return ["'overall' must be {A: {score, reason}, B: {score, reason}}"]
    for arm in "AB":
        errors += [f"{arm}: {e}" for e in validate_grade(arm_view(raw, arm), spec_ext)]
    return errors


def quote_errors(raw: dict, intents: dict) -> list[dict]:
    errors = []
    for beh in raw["behaviors"]:
        if beh["id"].startswith("NEW-"):
            src = SOURCES[beh["source"]]
            if not grounded(beh["evidence_quote"], intents[src]):
                errors.append({"path": f"{beh['id']}.evidence_quote", "source": beh["source"],
                               "original": beh["evidence_quote"], "reason": beh["statement"]})
        for arm in "AB":
            entry = beh[arm]
            quote = entry["intent_quote"]
            if (entry["basis"] in ("stated", "unverified") or quote.strip()) \
                    and not grounded(quote, intents[arm]):
                errors.append({"path": f"{beh['id']}.{arm}.intent_quote",
                               "source": f"intent_{arm.lower()}", "original": quote,
                               "reason": entry["reason"]})
    for amb in raw.get("ambiguities", []):
        for arm in "AB":
            quote = amb.get(f"quote_{arm.lower()}", "") or ""
            if quote.strip() and not grounded(quote, intents[arm]):
                errors.append({"path": f"{amb['id']}.quote_{arm.lower()}",
                               "source": f"intent_{arm.lower()}", "original": quote,
                               "reason": f"supports choice {amb.get('choice_' + arm.lower())!r}"})
    return errors


def apply_quote_repairs(raw: dict, errors: list[dict], payload: object, intents: dict):
    revised, changes = deepcopy(raw), []
    wanted = {e["path"]: e for e in errors}
    reps = payload.get("replacements") if isinstance(payload, dict) else None
    for rep in reps if isinstance(reps, list) else []:
        if not isinstance(rep, dict) or rep.get("path") not in wanted:
            continue
        text, err = rep.get("replacement"), wanted.pop(rep["path"])
        source = intents[SOURCES[err["source"]]]
        if not isinstance(text, str) or not grounded(text, source):
            continue
        parts = rep["path"].split(".")
        target = next((b for b in revised["behaviors"] if b["id"] == parts[0]), None)
        if target is None:
            target = next(a for a in revised["ambiguities"] if a.get("id") == parts[0])
        if len(parts) == 3:
            target = target[parts[1]]
        target[parts[-1]] = text
        changes.append({"path": rep["path"], "before": err["original"], "after": text})
    return revised, changes


Complete = Callable[..., Reply]


def build_pair(instance_id: str, problem_statement: str, spec: dict, intents: dict,
               complete: Complete, *, variant: str | None = None) -> dict:
    items = spec["items"]
    prompt = build_pair_prompt(problem_statement, items, intents["A"], intents["B"])
    tag = f"{variant}-" if variant else ""
    first = complete(prompt, system=PAIR_SYSTEM, prompt_version=PAIR_VERSION, variant=variant)
    raw, notes = normalise_pair(extract_json(first.text), items)
    errors = validate_pair(raw, items)
    responses = {"first": _meta(first), "repair": None, "quote_repair": None}
    structural = {"used": bool(errors), "first_round_errors": errors}
    if errors:
        second = complete(build_pair_repair_prompt(prompt, first.text, errors),
                          system=PAIR_SYSTEM, prompt_version=PAIR_REPAIR_VERSION,
                          variant=f"{tag}repair-1")
        responses["repair"] = _meta(second)
        raw2, notes2 = normalise_pair(extract_json(second.text), items)
        errors = validate_pair(raw2, items)
        notes += notes2
        if not errors:
            raw = raw2
    record = {"instance_id": instance_id, "step": "intent_pair", "prompt_version": PAIR_VERSION,
              "variant": variant,
              "inputs": {"problem_statement_sha256": sha256(problem_statement),
                         "intent_a_sha256": sha256(intents["A"]),
                         "intent_b_sha256": sha256(intents["B"]),
                         "spec_sha256": spec["spec_sha256"],
                         "spec_prompt_version": spec["prompt_version"]},
              "structural_repair": structural, "normalised": notes, "responses": responses}
    if errors:
        record.update(status="invalid", errors=errors)
        return record

    quote_repair = {"used": False, "changes": []}
    bad = quote_errors(raw, intents)
    if bad:
        fix = complete(build_pair_quote_prompt(intents["A"], intents["B"], bad),
                       system=PAIR_QUOTE_SYSTEM, prompt_version=PAIR_QUOTE_VERSION,
                       variant=f"{tag}quotes-1")
        responses["quote_repair"] = _meta(fix)
        raw, changes = apply_quote_repairs(raw, bad, extract_json(fix.text), intents)
        quote_repair = {"used": True, "requested": [e["path"] for e in bad], "changes": changes}

    # A NEW behavior whose evidence cannot be found in its source intent is dropped.
    dropped_new, behaviors = [], []
    for beh in raw["behaviors"]:
        if beh["id"].startswith("NEW-") and not grounded(
                beh["evidence_quote"], intents[SOURCES[beh["source"]]]):
            dropped_new.append({"id": beh["id"], "statement": beh["statement"],
                                "reason": "evidence_quote not found in its source intent"})
            continue
        behaviors.append(beh)
    raw = {**raw, "behaviors": behaviors}
    new_items = [_new_spec(b) for b in behaviors if b["id"].startswith("NEW-")]
    for spec_item, beh in zip(new_items, [b for b in behaviors if b["id"].startswith("NEW-")]):
        spec_item["evidence_quote"] = beh["evidence_quote"]
    spec_ext = items + new_items

    arms = {arm: check_grade(arm_view(raw, arm), spec_ext, intents[arm]) for arm in "AB"}
    record.update(status="ok", errors=[], quote_repair=quote_repair, new_behaviors=new_items,
                  dropped_new=dropped_new, arms=arms, model_answer=raw)
    return record


def compute_pair(pair: dict, spec: dict, key: dict, alignment: dict | None = None) -> dict:
    """Unmask and compute option B's signals for one instance."""
    if pair.get("status") != "ok":
        return {"status": "invalid", "errors": ["pairwise grade is not ok"]}
    if pair["inputs"]["spec_sha256"] != spec["spec_sha256"]:
        return {"status": "invalid", "errors": ["pairwise grade used a different checklist"]}
    if {key.get("A"), key.get("B")} != {"gold", "candidate"}:
        return {"status": "invalid", "errors": ["key.json does not map A/B to gold/candidate"]}
    if alignment is not None and any(
            alignment["inputs"][f"intent_{a.lower()}_sha256"] != pair["inputs"][f"intent_{a.lower()}_sha256"]
            for a in "AB"):
        return {"status": "invalid", "errors": ["graded intents differ from the old verdict's"]}
    arm_of = {key["A"]: "A", key["B"]: "B"}
    gold = {i["id"]: i for i in pair["arms"][arm_of["gold"]]["items"]}
    cand = {i["id"]: i for i in pair["arms"][arm_of["candidate"]]["items"]}
    rows, weight, diff, gsum, csum, biggest = [], 0.0, 0.0, 0.0, 0.0, 0.0
    for item_id, g in gold.items():
        c, w = cand[item_id], g["weight"]
        d = abs(g["score"] - c["score"])
        weight += w
        diff += w * d
        gsum += w * g["score"]
        csum += w * c["score"]
        biggest = max(biggest, d)
        rows.append({"id": item_id, "type": g["type"], "weight": w, "gold": g["score"],
                     "candidate": c["score"], "gold_flags": g["flags"],
                     "candidate_flags": c["flags"]})
    g_amb = {a["id"]: a["choice"] for a in pair["arms"][arm_of["gold"]]["ambiguities"]}
    c_amb = {a["id"]: a["choice"] for a in pair["arms"][arm_of["candidate"]]["ambiguities"]}
    amb_rows = [{"id": i, "gold": g_amb[i], "candidate": c_amb[i],
                 "differ": amb_differ(g_amb[i], c_amb[i])} for i in g_amb]
    G, C = gsum / weight, csum / weight
    go = pair["arms"][arm_of["gold"]]["overall"]["score"]
    co = pair["arms"][arm_of["candidate"]]["overall"]["score"]
    result = {
        "status": "ok", "errors": [],
        "roles": {"gold": arm_of["gold"], "candidate": arm_of["candidate"]},
        "pair_disagreement": diff / weight,
        "pair_max_diff": biggest,
        "pair_gold_score": G, "pair_cand_score": C, "pair_signed_gap": G - C,
        "pair_holistic_gap": abs(go - co), "pair_gold_overall": go, "pair_cand_overall": co,
        "amb_differ": sum(r["differ"] for r in amb_rows), "amb_items": len(amb_rows),
        "new_behaviors": sum(r["type"] == "NEW" for r in rows),
        "new_dropped": len(pair.get("dropped_new", [])),
        "items": rows, "ambiguities": amb_rows,
        "flags": sorted({f"{who}:{f}" for who, arm in (("gold", arm_of["gold"]),
                                                      ("candidate", arm_of["candidate"]))
                         for f in pair["arms"][arm]["flags"]}),
        "ordinal_baseline": None, "old_verdict": None, "old_verdict_flag": None,
    }
    if alignment is not None:
        comp = alignment["comparison"]
        result.update(ordinal_baseline=abs(RATING[comp["gold"]["alignment"]]
                                           - RATING[comp["candidate"]["alignment"]]),
                      old_verdict=comp["verdict"],
                      old_verdict_flag=int(comp["verdict"] == "gold_more_aligned"))
    return result


def _meta(reply) -> dict:
    return {"sha256": sha256(reply.text), "cached": reply.cached,
            "seconds": round(reply.seconds, 1)}
