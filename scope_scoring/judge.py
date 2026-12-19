"""Variant J: run the pairwise scope judge in both orders and average per unit.

Each order is one call (plus one repair round if the answer fails the checks,
plus one fresh retry if it still fails).  Scores are mapped from A/B back to
gold/candidate in code; the two orders are averaged per unit and arm.  If only
one order gives a valid answer, it is used alone and the result is flagged.
"""

from __future__ import annotations

import re
from typing import Callable

from scope_analysis.stage1.llm import LLMSettings, complete
from scope_analysis.stage3.packet import issue_ids, patch_ids

from .prompt import (LEVELS, PAIR_SYSTEM, PAIR_VERSION, build_pair_prompt,
                     build_repair_prompt)
from .units import ARMS

ORDERS = (("gold", "candidate"), ("candidate", "gold"))
ID_PATTERN = re.compile(r"\b(?:[AB]\.[ESCG]\d+|(?:REQ|OUT|TRIG|PRES|FAIL|AMB)-\d+|L\d+)\b")


def _parse(text: str):
    from intent_comparison.transport import extract_json
    value = extract_json(text)
    return value if isinstance(value, dict) else None


def _level(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number in LEVELS else None


def validate_pair(raw: dict, issue: dict, patches: dict, units: list[dict],
                  order: tuple[str, str]) -> tuple[dict, list[str]]:
    """Check one answer.  Returns ({unit id: {A: {...}, B: {...}}}, errors).

    A unit a patch does not touch must score 1 for that patch (requirement
    units excepted); a different score is overridden to 1 and recorded, not
    treated as an error."""
    errors: list[str] = []
    known = issue_ids(issue) | patch_ids(patches[order[0]], "A") | patch_ids(patches[order[1]], "B")
    expected = {u["id"]: u for u in units}
    given = raw.get("units") if isinstance(raw.get("units"), list) else []
    seen: dict[str, dict] = {}
    overrides: list[str] = []
    for entry in given:
        uid = entry.get("id") if isinstance(entry, dict) else None
        if uid not in expected:
            errors.append(f"unknown unit {uid!r}")
            continue
        if uid in seen:
            errors.append(f"unit {uid} is scored twice")
            continue
        unit, clean = expected[uid], {}
        for side, arm in zip("AB", order):
            part = entry.get(side) if isinstance(entry.get(side), dict) else {}
            score = _level(part.get("score"))
            if score is None:
                errors.append(f"{uid}.{side} score {part.get('score')!r} must be one of "
                              f"{', '.join(str(x).rstrip('0').rstrip('.') or '0' for x in LEVELS)}")
                continue
            reason = str(part.get("reason") or "").strip()
            if not reason:
                errors.append(f"{uid}.{side} needs a reason")
            cited = sorted(set(ID_PATTERN.findall(reason)))
            unknown = [i for i in cited if i not in known]
            if unknown:
                errors.append(f"{uid}.{side} reason cites unknown IDs {unknown}")
            if unit["kind"] != "requirement" and not unit["refs"][arm] and score != 1.0:
                overrides.append(f"{uid}.{side} untouched: {score} -> 1")
                score = 1.0
            clean[side] = {"score": score, "reason": reason, "cites": cited}
        seen[uid] = clean
    missing = [uid for uid in expected if uid not in seen]
    if missing:
        errors.append(f"units not scored: {', '.join(missing)}")
    return {"units": seen, "overrides": overrides}, errors


def judge_order(issue: dict, patches: dict, units: list[dict], order: tuple[str, str],
                settings: LLMSettings, transport: Callable | None = None,
                variant: str = "") -> dict:
    tag = "-".join(order) + (f"-{variant}" if variant else "")
    prompt = build_pair_prompt(issue, patches, units, order)
    response = complete(prompt, system=PAIR_SYSTEM, prompt_version=PAIR_VERSION,
                        settings=settings, transport=transport, variant=tag)
    raw = _parse(response.text)
    result, errors = (validate_pair(raw, issue, patches, units, order) if raw is not None
                      else ({}, ["the answer was not a JSON object"]))
    first_errors, repaired = list(errors), False
    if errors:
        retry = complete(build_repair_prompt(prompt, response.text, errors), system=PAIR_SYSTEM,
                         prompt_version=PAIR_VERSION, settings=settings, transport=transport,
                         variant=f"{tag}-repair-1")
        raw = _parse(retry.text)
        if raw is not None:
            result, errors = validate_pair(raw, issue, patches, units, order)
            response, repaired = retry, True
    return {"order": {"A": order[0], "B": order[1]}, "result": result, "errors": errors,
            "first_errors": first_errors, "valid": not errors, "repaired": repaired,
            "cached": response.cached, "prompt_sha256": response.prompt_sha256,
            "response_sha256": response.response_sha256}


def per_arm(run: dict) -> dict[str, dict[str, float]]:
    """{unit id: {gold: score, candidate: score}} for one valid run."""
    side_of = {arm: side for side, arm in run["order"].items()}
    return {uid: {arm: entry[side_of[arm]]["score"] for arm in ARMS}
            for uid, entry in run["result"]["units"].items()}


def judge_pair(issue: dict, patches: dict, units: list[dict], settings: LLMSettings,
               transport: Callable | None = None, variant: str = "") -> dict:
    runs = []
    for order in ORDERS:
        run = judge_order(issue, patches, units, order, settings, transport, variant)
        run["retried"] = False
        if not run["valid"]:                       # one fresh attempt, not the cache
            run = judge_order(issue, patches, units, order, settings, transport,
                              f"{variant}-retry" if variant else "retry")
            run["retried"] = True
        runs.append(run)
    valid = [per_arm(r) for r in runs if r["valid"]]
    status = {2: "ok", 1: "single_order", 0: "invalid"}[len(valid)]
    scores: dict[str, dict] = {}
    for unit in units:
        uid = unit["id"]
        if not valid:
            break
        per_order = [v[uid] for v in valid]
        scores[uid] = {arm: sum(p[arm] for p in per_order) / len(per_order) for arm in ARMS}
        if len(per_order) == 2:
            scores[uid]["order_gap"] = max(abs(per_order[0][a] - per_order[1][a]) for a in ARMS)
    return {"status": status, "prompt_version": PAIR_VERSION, "model": settings.model,
            "reasoning_effort": settings.reasoning_effort, "units": units,
            "scores": scores, "runs": runs}
