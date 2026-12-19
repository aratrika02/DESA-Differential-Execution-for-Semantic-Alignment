"""Step 1: the issue-only intent checklist, validated by code.

The model sees the problem statement and nothing else. Its answer is checked:

  * every issue_quote must be grounded in the problem statement (the existing
    comparison validator's normalisation, without its ellipsis rule);
  * ids are unique and carry their type's prefix;
  * AMB items list 2-4 distinct options; STATE items say new or existing;
  * at least one FIX or RULE item, at most MAX_ITEMS items;
  * option_states (the option's settings) map one-to-one onto items: every
    setting has one item, no item covers two settings, every STATE item covers
    exactly one setting, and the default setting is listed.

One repair round is allowed, with the failures listed. After it, a bad item is
dropped and logged; a spec-level failure makes the instance invalid; a
settings-coverage problem is kept as a warning (the checklist is still used).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Callable

from intent_comparison.cli import _normalise_excerpt
from intent_comparison.transport import extract_json

from .prompt import (
    MAX_ITEMS, SPEC_SYSTEM, SPEC_VERSION, build_spec_prompt, build_spec_repair_prompt,
)

TYPES = ("FIX", "RULE", "STATE", "PRES", "AMB")
WEIGHTS = {"FIX": 2, "RULE": 2, "STATE": 1, "PRES": 1, "AMB": 1}
BASES = ("explicit", "inferred")
STATE_KINDS = ("new", "existing")
FIELDS = ("id", "type", "statement", "issue_quote", "basis", "options")
_ID = re.compile(r"^(FIX|RULE|STATE|PRES|AMB)-([1-9][0-9]*)$")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def grounded(quote: object, source: str) -> bool:
    """Exact, or equal after the comparison validator's normalisation.

    Normalisation removes code ticks, evidence IDs, traceback line numbers and
    comment markers, collapses whitespace and ignores case. Unlike the
    comparison validator, fragments joined by an ellipsis are NOT accepted.
    """
    if not isinstance(quote, str) or not quote.strip():
        return False
    if quote in source:
        return True
    normal_quote = _normalise_excerpt(quote)
    if not normal_quote:
        return False
    normal_source = _normalise_excerpt(source)
    return (normal_quote in normal_source
            or normal_quote.casefold() in normal_source.casefold())


def _check_item(item: object, problem_statement: str, seen: set[str]) -> tuple[dict | None, list[str]]:
    """Return (cleaned item, reasons). Reasons non-empty means the item fails."""
    if not isinstance(item, dict):
        return None, ["item is not a JSON object"]
    reasons = []
    item_id = item.get("id")
    kind = item.get("type")
    if not isinstance(item_id, str) or not _ID.match(item_id):
        reasons.append(f"id {item_id!r} is not TYPE-number (e.g. FIX-1)")
    elif item_id.split("-")[0] != kind:
        reasons.append(f"id {item_id!r} does not match type {kind!r}")
    elif item_id in seen:
        reasons.append(f"id {item_id!r} is used twice")
    if kind not in TYPES:
        reasons.append(f"type {kind!r} is not one of {', '.join(TYPES)}")
    statement = item.get("statement")
    if not isinstance(statement, str) or not statement.strip():
        reasons.append("statement is empty")
    if item.get("basis") not in BASES:
        reasons.append(f"basis {item.get('basis')!r} is not explicit or inferred")
    quote = item.get("issue_quote")
    if not grounded(quote, problem_statement):
        reasons.append(f"issue_quote is not an exact excerpt of the issue: {quote!r}")

    cleaned = {key: item.get(key) for key in FIELDS[:5]}
    if kind == "STATE":
        if item.get("state_kind") not in STATE_KINDS:
            reasons.append(f"STATE state_kind {item.get('state_kind')!r} is not new or existing")
        cleaned["state_kind"] = item.get("state_kind")
    if kind == "AMB":
        options = item.get("options")
        if (not isinstance(options, list)
                or not all(isinstance(o, str) and o.strip() for o in options)):
            reasons.append("AMB options must be a list of non-empty strings")
        else:
            distinct = list(dict.fromkeys(o.strip() for o in options))
            if not 2 <= len(distinct) <= 4:
                reasons.append(f"AMB needs 2-4 distinct options, got {len(distinct)}")
            cleaned["options"] = distinct
    if isinstance(item_id, str):
        seen.add(item_id)
    return cleaned, reasons


def expects(item: dict) -> str:
    """What the item asks of a patch, which decides how silence is scored.

    "change": the patch must DO something (FIX, RULE, a new STATE); an intent
    that never mentions it scores 0.0. "keep": the patch must NOT break
    something (PRES, an existing STATE); an intent that never mentions it and
    describes no change reaching it scores 1.0 (basis "untouched"). AMB items
    are compared, not scored.
    """
    if item["type"] == "AMB":
        return "compare"
    if item["type"] == "PRES" or item.get("state_kind") == "existing":
        return "keep"
    return "change"


def validate_spec(raw: object, problem_statement: str) -> tuple[list[dict], list[dict], list[str]]:
    """Return (kept items, dropped items with reasons, spec-level errors)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return [], [], ["response must be a JSON object with an 'items' list"]
    kept, dropped, seen = [], [], set()
    for item in raw["items"]:
        cleaned, reasons = _check_item(item, problem_statement, seen)
        if reasons:
            dropped.append({"item": item, "reasons": reasons})
        else:
            kept.append({**cleaned, "weight": WEIGHTS[cleaned["type"]],
                         "expects": expects(cleaned)})
    errors = []
    if len(raw["items"]) > MAX_ITEMS:
        errors.append(f"{len(raw['items'])} items; the maximum is {MAX_ITEMS}")
    if not any(item["type"] in ("FIX", "RULE") for item in kept):
        errors.append("no valid FIX or RULE item")
    return kept, dropped, errors


def check_option_states(raw: object, kept: list[dict]) -> tuple[list[dict], list[str]]:
    """Check the option's settings list against the kept items.

    Returns (cleaned settings, problems). Problems go to the repair round; any
    left afterwards become warnings, not a failed checklist.
    """
    if not isinstance(raw, dict):
        return [], []
    entries = raw.get("option_states", [])
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        return [], ["option_states must be a list (use [] when the issue touches no option)"]
    by_id = {item["id"]: item for item in kept}
    states, problems, owner = [], [], {}
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            problems.append(f"option_states[{index}] is not a JSON object")
            continue
        name, default, cover = entry.get("state"), entry.get("default"), entry.get("covered_by")
        if isinstance(default, str) and default.strip().lower() in ("true", "false"):
            default = default.strip().lower() == "true"   # format slip, not a judgment
        label = f"option setting {name!r}" if isinstance(name, str) else f"option_states[{index}]"
        if not isinstance(name, str) or not name.strip():
            problems.append(f"option_states[{index}] has no state name")
        if not isinstance(default, bool):
            problems.append(f"{label}: default must be true or false")
        if not isinstance(cover, str) or cover not in by_id:
            problems.append(f"{label} has no item: covered_by {cover!r} is not a kept item id")
        elif by_id[cover]["type"] == "PRES":
            problems.append(f"{label} is covered by {cover}; a setting belongs in a STATE, FIX, "
                            "RULE or AMB item, not PRES")
        elif cover in owner:
            problems.append(f"{cover} covers two settings ({owner[cover]!r} and {name!r}); "
                            "give each setting its own item")
        else:
            owner[cover] = name
        states.append({"state": name, "default": default, "covered_by": cover})
    for item in kept:
        if item["type"] == "STATE" and item["id"] not in owner:
            problems.append(f"{item['id']} is not the item for any listed setting; list its "
                            "setting, or remove it if another item already covers that setting")
    if states and not any(state["default"] is True for state in states):
        problems.append("option_states does not list the absent/default/OFF setting")
    return states, problems


def repair_messages(dropped: list[dict], errors: list[str]) -> list[str]:
    messages = list(errors)
    for entry in dropped:
        item = entry["item"]
        label = item.get("id", "?") if isinstance(item, dict) else "?"
        messages.extend(f"{label}: {reason}" for reason in entry["reasons"])
    return messages


@dataclass
class Reply:
    text: str
    cached: bool
    seconds: float


# complete(prompt, system=..., variant=...) -> object with .text/.cached/.seconds
Complete = Callable[..., Reply]


def build_spec(instance_id: str, problem_statement: str, complete: Complete,
               *, variant: str | None = None) -> dict:
    """Run Step 1 for one instance and return the record to save."""
    prompt = build_spec_prompt(problem_statement)
    first = complete(prompt, system=SPEC_SYSTEM, variant=variant)
    raw = extract_json(first.text)
    kept, dropped, errors = validate_spec(raw, problem_statement)
    states, coverage = check_option_states(raw, kept)
    first_errors = repair_messages(dropped, errors) + coverage
    responses = {"first": _response_meta(first), "repair": None}
    final_text, repair_parsed = first.text, None

    if first_errors:
        repair_variant = f"{variant}-repair-1" if variant else "repair-1"
        second = complete(
            build_spec_repair_prompt(prompt, first.text, first_errors),
            system=SPEC_SYSTEM, variant=repair_variant,
        )
        responses["repair"] = _response_meta(second)
        raw2 = extract_json(second.text)
        repair_parsed = raw2 is not None
        if raw2 is not None:
            kept, dropped, errors = validate_spec(raw2, problem_statement)
            states, coverage = check_option_states(raw2, kept)
            final_text = second.text

    record = {
        "instance_id": instance_id,
        "step": "intent_spec",
        "prompt_version": SPEC_VERSION,
        "variant": variant,
        "status": "invalid" if errors else "ok",
        "errors": errors,
        "inputs": {"problem_statement_sha256": sha256(problem_statement)},
        "weights": WEIGHTS,
        "items": kept,
        "option_states": states,
        "warnings": coverage,
        "spec_sha256": sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False)),
        "dropped": dropped,
        "repair": {"used": bool(first_errors), "first_round_errors": first_errors,
                   "parsed": repair_parsed},
        "responses": responses,
        "counts": {kind: sum(item["type"] == kind for item in kept) for kind in TYPES},
        "expects": {e: sum(item["expects"] == e for item in kept)
                    for e in ("change", "keep", "compare")},
    }
    if errors:
        record["final_response_text"] = final_text
    return record


def _response_meta(reply) -> dict:
    return {"sha256": sha256(reply.text), "cached": reply.cached,
            "seconds": round(reply.seconds, 1)}
