"""Steps 3 and 4: grade one anonymous patch against the checklist, then check
the grade in code.

The grader sees the problem statement, the checklist (id, type, change/keep,
statement, AMB options) and ONE patch's intent. It never sees the other
patch, which arm is gold, item weights, tests or code. Nothing here reads the
anonymous-arm key; unmasking is Step 5.

Step 4 never changes a judgment except by the fixed rules written in the plan:
silence is 0.0 on a change item and 1.0 on a keep item, a basis that does not
fit the item is swapped, a gap alone does not lower a "stated" item's score, and
an AMB choice that is not a listed option becomes "unclear". Everything else is
flagged, not altered. The grader's own score and basis are always kept.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import numbers
from typing import Callable

from intent_comparison.transport import extract_json

from .grade_prompt import (
    GRADE_REPAIR_VERSION, GRADE_SYSTEM, GRADE_VERSION, QUOTE_REPAIR_SYSTEM,
    QUOTE_REPAIR_VERSION, build_grade_prompt, build_grade_repair_prompt,
    build_quote_repair_prompt,
)
from .spec import Reply, grounded, sha256

BASES = ("stated", "unverified", "not_mentioned", "untouched")
KINDS = ("failure", "gap")
SILENT = {"change": ("not_mentioned", 0.0), "keep": ("untouched", 1.0)}


def _is_score(value) -> bool:
    return (isinstance(value, numbers.Real) and not isinstance(value, bool)
            and 0.0 <= float(value) <= 1.0)


def _str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


LIST_FIELDS = ("cases_satisfied", "cases_not_satisfied", "problems", "evidence_ids")


def normalise_grade(raw: object, spec_items: list[dict]) -> tuple[object, list[str]]:
    """Fix format slips without touching a judgment: an AMB item that also
    appears under "items" is dropped from "items" when it is under "ambiguities",
    and a list field given as null (or left out) becomes an empty list."""
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return raw, []
    amb = {i["id"] for i in spec_items if i["type"] == "AMB"}
    listed = {e.get("id") for e in raw.get("ambiguities") or [] if isinstance(e, dict)}
    keep, notes = [], []
    for entry in raw["items"]:
        item_id = entry.get("id") if isinstance(entry, dict) else None
        if item_id in amb and item_id in listed:
            notes.append(f"dropped duplicate {item_id} from items (already under ambiguities)")
            continue
        if isinstance(entry, dict):
            empty = [f for f in LIST_FIELDS if entry.get(f) is None]
            if empty:
                entry = {**entry, **{f: [] for f in empty}}
                notes.append(f"{item_id}: {', '.join(empty)} null or missing, read as []")
        keep.append(entry)
    return {**raw, "items": keep}, notes


def validate_grade(raw: object, spec_items: list[dict]) -> list[str]:
    """Structural checks (Step 4, check 0). Returns errors; empty means usable."""
    if not isinstance(raw, dict):
        return ["response must be a JSON object"]
    errors = []
    scored = [i["id"] for i in spec_items if i["type"] != "AMB"]
    amb = {i["id"]: i for i in spec_items if i["type"] == "AMB"}

    items = raw.get("items")
    if not isinstance(items, list):
        errors.append("'items' must be a list")
        items = []
    seen = []
    for entry in items:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            errors.append("every entry in 'items' needs an 'id'")
            continue
        item_id = entry["id"]
        seen.append(item_id)
        if item_id not in scored:
            errors.append(f"{item_id} is not a scored checklist item")
            continue
        if entry.get("basis") not in BASES:
            errors.append(f"{item_id}: basis {entry.get('basis')!r} is not one of {', '.join(BASES)}")
        if not _is_score(entry.get("score")):
            errors.append(f"{item_id}: score must be a number from 0 to 1")
        for field in ("cases_satisfied", "cases_not_satisfied", "evidence_ids"):
            if not _str_list(entry.get(field)):
                errors.append(f"{item_id}: {field} must be a list of strings")
        problems = entry.get("problems")
        if not isinstance(problems, list) or not all(
                isinstance(p, dict) and p.get("kind") in KINDS and isinstance(p.get("text"), str)
                for p in problems):
            errors.append(f"{item_id}: problems must be a list of {{kind: failure|gap, text}}")
        for field in ("intent_quote", "reason"):
            if not isinstance(entry.get(field), str):
                errors.append(f"{item_id}: {field} must be a string")
    for item_id in scored:
        count = seen.count(item_id)
        if count != 1:
            errors.append(f"{item_id} is graded {count} times; grade it exactly once")

    ambiguities = raw.get("ambiguities")
    if not isinstance(ambiguities, list):
        errors.append("'ambiguities' must be a list")
        ambiguities = []
    seen_amb = []
    for entry in ambiguities:
        if not isinstance(entry, dict) or entry.get("id") not in amb:
            errors.append(f"ambiguity entry {entry!r} does not name an AMB item")
            continue
        seen_amb.append(entry["id"])
        if not isinstance(entry.get("intent_quote", ""), str):
            errors.append(f"{entry['id']}: intent_quote must be a string")
    for item_id in amb:
        if seen_amb.count(item_id) != 1:
            errors.append(f"{item_id} must appear exactly once in 'ambiguities'")

    overall = raw.get("overall")
    if not (isinstance(overall, dict) and _is_score(overall.get("score"))
            and isinstance(overall.get("reason"), str)):
        errors.append("'overall' must be {score: number from 0 to 1, reason: string}")
    return errors


def _choice(value, n_options: int) -> str | None:
    """Normalise an AMB choice to "1".."n" or "unclear"; None if invalid."""
    if isinstance(value, bool):
        return None
    if isinstance(value, numbers.Integral):
        value = str(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text == "unclear":
            return "unclear"
        if text.isdigit() and 1 <= int(text) <= n_options:
            return str(int(text))
    return None


def quote_errors(raw: dict, intent: str) -> list[dict]:
    """Quotes that must be grounded in the intent and are not."""
    errors = []
    for entry in raw["items"]:
        quote = entry["intent_quote"]
        needs = entry["basis"] in ("stated", "unverified")
        if (needs or quote.strip()) and not grounded(quote, intent):
            errors.append({"path": f"items.{entry['id']}", "original": quote,
                           "reason": entry["reason"]})
    for entry in raw["ambiguities"]:
        quote = entry.get("intent_quote", "") or ""
        if quote.strip() and not grounded(quote, intent):
            errors.append({"path": f"ambiguities.{entry['id']}", "original": quote,
                           "reason": f"supports choice {entry.get('choice')!r}"})
    return errors


def apply_quote_repairs(raw: dict, errors: list[dict], payload: object, intent: str) -> tuple[dict, list[dict]]:
    """Apply only grounded replacements to the listed quote fields."""
    revised, changes = deepcopy(raw), []
    wanted = {e["path"] for e in errors}
    replacements = payload.get("replacements") if isinstance(payload, dict) else None
    if not isinstance(replacements, list):
        return revised, changes
    for rep in replacements:
        if not isinstance(rep, dict) or rep.get("path") not in wanted:
            continue
        text = rep.get("replacement")
        if not isinstance(text, str) or not grounded(text, intent):
            continue
        section, item_id = rep["path"].split(".", 1)
        for entry in revised[section]:
            if entry.get("id") == item_id:
                changes.append({"path": rep["path"], "before": entry.get("intent_quote"),
                                "after": text})
                entry["intent_quote"] = text
        wanted.discard(rep["path"])
    return revised, changes


def check_grade(raw: dict, spec_items: list[dict], intent: str) -> dict:
    """Step 4, checks 1-8, on a structurally valid grade. Returns the final grade."""
    by_id = {i["id"]: i for i in spec_items}
    items_out, change_ids, not_mentioned = [], [], 0
    for entry in raw["items"]:
        spec = by_id[entry["id"]]
        expects = spec["expects"]
        item = {"id": entry["id"], "type": spec["type"], "expects": expects,
                "weight": spec["weight"], **{k: entry[k] for k in (
                    "basis", "cases_satisfied", "cases_not_satisfied", "problems",
                    "intent_quote", "evidence_ids", "reason")},
                "score": float(entry["score"]), "model_score": float(entry["score"]),
                "model_basis": entry["basis"], "flags": []}
        flags = item["flags"]
        silent_basis, silent_score = SILENT[expects]
        # 6b: a silence basis that does not fit the item is swapped.
        if item["basis"] in ("not_mentioned", "untouched") and item["basis"] != silent_basis:
            item["basis"] = silent_basis
            flags.append("basis_swapped")
        # 6: silence has a fixed score.
        if item["basis"] == silent_basis and item["score"] != silent_score:
            item["score"] = silent_score
            flags.append("forced_score")
        if item["basis"] == "untouched" and not item["reason"].strip():
            flags.append("untouched_no_reason")
        # 1: quote grounded in this patch's intent.
        quote = item["intent_quote"]
        if (item["basis"] in ("stated", "unverified") or quote.strip()) and not grounded(quote, intent):
            flags.append("quote_unverified")
        # 2: evidence IDs must appear in this patch's intent.
        unknown = [e for e in item["evidence_ids"] if e not in intent]
        if unknown:
            flags.append("unknown_evidence_id")
            item["unknown_evidence_ids"] = unknown
        # 3-5: score consistent with the listed cases and problems.
        failures = [p for p in item["problems"] if p["kind"] == "failure"]
        nothing_wrong = not item["cases_not_satisfied"] and not failures
        if item["basis"] == "stated":
            # A gap alone does not lower the score (fixed rule, like silence).
            if nothing_wrong and item["score"] < 1.0:
                item["score"] = 1.0
                flags.append("gap_not_lowered")
            if not item["cases_satisfied"] and item["score"] > 0.3:
                flags.append("score_high_for_cases")
        elif item["basis"] == "unverified" and nothing_wrong and item["score"] < 1.0:
            flags.append("unverified_lowered")      # review only; score kept
        if (item["cases_not_satisfied"] or failures) and item["score"] == 1.0:
            flags.append("score_full_despite_problems")
        if expects == "change":
            change_ids.append(item["id"])
            not_mentioned += item["basis"] == "not_mentioned"
        items_out.append(item)

    order = {i["id"]: n for n, i in enumerate(spec_items)}
    items_out.sort(key=lambda i: order[i["id"]])

    amb_out = []
    for entry in raw["ambiguities"]:
        spec = by_id[entry["id"]]
        choice = _choice(entry.get("choice"), len(spec["options"]))
        flags = []
        if choice is None:
            choice, flags = "unclear", ["invalid_choice"]
        quote = entry.get("intent_quote", "") or ""
        if quote.strip() and not grounded(quote, intent):
            flags.append("quote_unverified")
        amb_out.append({"id": entry["id"], "weight": spec["weight"], "choice": choice,
                        "model_choice": entry.get("choice"), "intent_quote": quote,
                        "flags": flags})
    amb_out.sort(key=lambda i: order[i["id"]])

    flagged = sorted({f for i in items_out + amb_out for f in i["flags"]})
    return {
        "items": items_out,
        "ambiguities": amb_out,
        "overall": {"score": float(raw["overall"]["score"]),
                    "reason": raw["overall"]["reason"]},
        "low_coverage": bool(change_ids) and not_mentioned * 2 > len(change_ids),
        "counts": {"change_items": len(change_ids), "not_mentioned": not_mentioned,
                   "untouched": sum(i["basis"] == "untouched" for i in items_out),
                   "flagged_items": sum(bool(i["flags"]) for i in items_out + amb_out)},
        "flags": flagged,
    }


Complete = Callable[..., Reply]


def build_grade(instance_id: str, arm: str, problem_statement: str, spec: dict,
                intent: str, complete: Complete, *, variant: str | None = None) -> dict:
    """Run Steps 3 and 4 for one anonymous arm and return the record to save."""
    items = spec["items"]
    prompt = build_grade_prompt(problem_statement, items, intent)
    tag = f"{variant}-" if variant else ""
    first = complete(prompt, system=GRADE_SYSTEM, prompt_version=GRADE_VERSION,
                     variant=variant)
    raw, notes = normalise_grade(extract_json(first.text), items)
    errors = validate_grade(raw, items)
    responses = {"first": _meta(first), "repair": None, "quote_repair": None}
    structural = {"used": bool(errors), "first_round_errors": errors}
    if errors:
        second = complete(build_grade_repair_prompt(prompt, first.text, errors),
                          system=GRADE_SYSTEM, prompt_version=GRADE_REPAIR_VERSION,
                          variant=f"{tag}repair-1")
        responses["repair"] = _meta(second)
        raw2, notes2 = normalise_grade(extract_json(second.text), items)
        errors = validate_grade(raw2, items)
        notes += notes2
        if not errors:
            raw = raw2

    record = {
        "instance_id": instance_id,
        "step": "intent_grade",
        "anonymous_arm": arm,
        "prompt_version": GRADE_VERSION,
        "variant": variant,
        "inputs": {"problem_statement_sha256": sha256(problem_statement),
                   "intent_sha256": sha256(intent),
                   "spec_sha256": spec["spec_sha256"],
                   "spec_prompt_version": spec["prompt_version"]},
        "structural_repair": structural,
        "normalised": notes,
        "responses": responses,
    }
    if errors:
        record.update(status="invalid", errors=errors)
        return record

    quote_repair = {"used": False, "changes": []}
    bad_quotes = quote_errors(raw, intent)
    if bad_quotes:
        fix = complete(build_quote_repair_prompt(intent, bad_quotes),
                       system=QUOTE_REPAIR_SYSTEM, prompt_version=QUOTE_REPAIR_VERSION,
                       variant=f"{tag}quotes-1")
        responses["quote_repair"] = _meta(fix)
        raw, changes = apply_quote_repairs(raw, bad_quotes, extract_json(fix.text), intent)
        quote_repair = {"used": True, "requested": [e["path"] for e in bad_quotes],
                        "changes": changes}

    record.update(status="ok", errors=[], quote_repair=quote_repair,
                  model_answer=raw, **check_grade(raw, items, intent))
    return record


def _meta(reply) -> dict:
    return {"sha256": sha256(reply.text), "cached": reply.cached,
            "seconds": round(reply.seconds, 1)}
