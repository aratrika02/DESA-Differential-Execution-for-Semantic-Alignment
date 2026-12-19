"""Stage 1.1/1.2: the issue-only specification, validated and frozen.

The model sees the problem statement and the code-like tokens mined from it --
nothing from the repository.  Its answer is then checked by code:

  * every evidence quote must occur in the problem statement (whitespace and
    typographic quotes normalised, nothing else);
  * explicit items need at least one valid quote; inferred items need an
    inference basis;
  * named components must appear in the problem statement;
  * ids must be unique and carry their section's prefix.

One repair round is allowed, with the failures listed.  Whatever still fails is
moved to `rejected` with its reasons -- never silently kept or dropped.
"""

from __future__ import annotations

import json
import re
from typing import Callable

from .identifiers import mine
from .issues import text_sha256
from .llm import LLMSettings, complete, sha256
from .prompts import ISSUE_SPEC_SYSTEM, ISSUE_SPEC_VERSION, issue_spec_prompt, repair_prompt
from .schema import (
    SECTION_PREFIX,
    Ambiguity,
    IssueRecord,
    IssueSpec,
    NamedComponent,
    RejectedItem,
    SpecItem,
    SpecProvenance,
)

_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'",
                         " ": " ", "​": ""})


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_QUOTES)).strip()


def grounded(quote: str, source: str) -> bool:
    quote = normalise(quote).strip(" .,;:")
    return bool(quote) and quote in normalise(source)


class SpecError(RuntimeError):
    pass


def extract_issue_spec(issue: IssueRecord, settings: LLMSettings,
                       transport: Callable | None = None) -> IssueSpec:
    tokens = [i.text for i in mine(issue.problem_statement).identifiers if i.strength == "strong"]
    prompt = issue_spec_prompt(issue.problem_statement, tokens)
    first = complete(prompt, system=ISSUE_SPEC_SYSTEM, prompt_version=ISSUE_SPEC_VERSION,
                     settings=settings, transport=transport)
    raw = _parse(first.text)
    kept, rejected, errors, checked = validate(raw, issue.problem_statement)
    final, repaired = first, False
    if errors:
        second = complete(repair_prompt(prompt, first.text, errors), system=ISSUE_SPEC_SYSTEM,
                          prompt_version=ISSUE_SPEC_VERSION, settings=settings,
                          transport=transport, variant="repair-1")
        try:
            raw2 = _parse(second.text)
        except SpecError:
            raw2 = None
        if raw2 is not None:
            kept, rejected, errors, checked = validate(raw2, issue.problem_statement)
            final, repaired = second, True
    return IssueSpec(
        instance_id=issue.instance_id,
        problem_statement_sha256=text_sha256(issue.problem_statement),
        rejected=rejected,
        provenance=SpecProvenance(
            prompt_version=ISSUE_SPEC_VERSION, model=settings.model,
            reasoning_effort=settings.reasoning_effort,
            prompt_sha256=first.prompt_sha256, response_sha256=final.response_sha256,
            cached=first.cached and final.cached, repaired=repaired,
            quotes_checked=checked["checked"], quotes_rejected=checked["rejected"],
        ),
        **kept,
    )


def _parse(text: str) -> dict:
    from intent_comparison.transport import extract_json
    value = extract_json(text)
    if not isinstance(value, dict):
        raise SpecError("the model did not return a JSON object")
    return value


def validate(raw: dict, problem_statement: str):
    """Return (kept fields, rejected items, error messages, quote counts)."""
    kept: dict = {"summary": str(raw.get("summary", "")).strip()}
    rejected: list[RejectedItem] = []
    errors: list[str] = []
    counts = {"checked": 0, "rejected": 0}
    if not kept["summary"]:
        errors.append("summary is empty")

    def check_quotes(quotes) -> list[str]:
        bad = []
        for quote in quotes:
            counts["checked"] += 1
            if not isinstance(quote, str) or not grounded(quote, problem_statement):
                counts["rejected"] += 1
                bad.append(quote)
        return bad

    seen_ids: set[str] = set()
    for section, prefix in SECTION_PREFIX.items():
        items = []
        for entry in raw.get(section, []) or []:
            reasons = []
            if not isinstance(entry, dict):
                errors.append(f"{section}: item is not an object")
                continue
            try:
                item = SpecItem(**{k: v for k, v in entry.items() if k in SpecItem.model_fields})
            except Exception as exc:          # noqa: BLE001
                reasons.append(f"malformed: {str(exc).splitlines()[0]}")
                item = None
            if item is not None:
                if not re.fullmatch(rf"{prefix}-\d+", item.id):
                    reasons.append(f"id {item.id!r} should look like {prefix}-1")
                elif item.id in seen_ids:
                    reasons.append(f"duplicate id {item.id}")
                if not item.statement.strip():
                    reasons.append("empty statement")
                bad = check_quotes(item.evidence_quotes)
                if bad:
                    reasons.append("not verbatim in the issue: " + "; ".join(repr(b) for b in bad))
                valid_quotes = [q for q in item.evidence_quotes if q not in bad]
                if item.explicitness == "explicit" and not valid_quotes:
                    reasons.append("explicit item without a verbatim quote")
                if item.explicitness == "inferred" and not (item.inference_basis or "").strip():
                    reasons.append("inferred item without an inference_basis")
            if reasons:
                label = entry.get("id", "?")
                errors.append(f"{section} {label}: " + " | ".join(reasons))
                rejected.append(RejectedItem(section=section, item=entry, reasons=reasons))
            else:
                seen_ids.add(item.id)
                items.append(item)
        kept[section] = items

    components = []
    for entry in raw.get("named_components", []) or []:
        reasons = []
        try:
            component = NamedComponent(**{k: v for k, v in entry.items()
                                          if k in NamedComponent.model_fields})
        except Exception as exc:              # noqa: BLE001
            component, reasons = None, [f"malformed: {str(exc).splitlines()[0]}"]
        if component is not None:
            if component.text not in problem_statement and not grounded(component.text, problem_statement):
                reasons.append(f"{component.text!r} does not appear in the issue")
            if check_quotes([component.evidence_quote]):
                reasons.append("evidence_quote is not verbatim in the issue")
        if reasons:
            errors.append(f"named_components {entry.get('text', '?')!r}: " + " | ".join(reasons))
            rejected.append(RejectedItem(section="named_components", item=entry, reasons=reasons))
        else:
            components.append(component)
    kept["named_components"] = components

    ambiguities = []
    for entry in raw.get("ambiguities", []) or []:
        reasons = []
        try:
            amb = Ambiguity(**{k: v for k, v in entry.items() if k in Ambiguity.model_fields})
        except Exception as exc:              # noqa: BLE001
            amb, reasons = None, [f"malformed: {str(exc).splitlines()[0]}"]
        if amb is not None:
            if not re.fullmatch(r"AMB-\d+", amb.id) or amb.id in seen_ids:
                reasons.append(f"bad or duplicate id {amb.id!r}")
            bad = check_quotes(amb.evidence_quotes)
            if bad:
                reasons.append("not verbatim in the issue: " + "; ".join(repr(b) for b in bad))
        if reasons:
            errors.append(f"ambiguities {entry.get('id', '?')}: " + " | ".join(reasons))
            rejected.append(RejectedItem(section="ambiguities", item=entry, reasons=reasons))
        else:
            seen_ids.add(amb.id)
            ambiguities.append(amb)
    kept["ambiguities"] = ambiguities

    if not kept["requirements"] and not kept["expected_outcomes"]:
        errors.append("no valid requirement or expected outcome")
    return kept, rejected, errors, counts


def spec_is_current(existing: dict, issue: IssueRecord, settings: LLMSettings) -> bool:
    """A frozen spec is reused only for the same issue text, prompt and model."""
    prov = existing.get("provenance", {})
    return (existing.get("problem_statement_sha256") == text_sha256(issue.problem_statement)
            and prov.get("prompt_version") == ISSUE_SPEC_VERSION
            and prov.get("model") == settings.model
            and prov.get("reasoning_effort") == settings.reasoning_effort)
