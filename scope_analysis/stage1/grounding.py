"""Stage 1.5-1.6: ground frozen issue items in retrieved base code.

The model chooses among retrieved candidates only.  Code then checks every
answer (known item ids, known stable ids, allowed roles/relationships, no
model-assigned `definite`, evidence lines inside the candidate).

Confidence is the model's (`possible` / `weak`), with one exception decided by
code: a `symptom_site` mapping becomes `definite` when the issue's own
traceback passes through that definition (a traceback frame resolves to it,
or a quoted traceback line occurs only there).  That the issue names a symbol
is recorded separately as `named_in_issue`; it says nothing about the role.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Callable, get_args

from .llm import LLMSettings, complete
from .prompts import GROUNDING_SYSTEM, GROUNDING_VERSION, grounding_prompt, repair_prompt
from .schema import (
    Alternative,
    AlternativeOption,
    Grounding,
    GroundingProvenance,
    ItemGrounding,
    IssueSpec,
    Mapping,
    NamedSymbol,
    Relationship,
    RejectedItem,
    Retrieval,
    ScopeRole,
    SourceExcerpt,
)

GROUNDED_SECTIONS = ("requirements", "triggers", "expected_outcomes",
                     "preservation_requirements", "observed_failures")
ROLES = set(get_args(ScopeRole))
RELATIONSHIPS = set(get_args(Relationship))


def canonical_sha256(payload: dict) -> str:
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def spec_items(spec: IssueSpec) -> list[dict]:
    return [item.model_dump() for section in GROUNDED_SECTIONS for item in getattr(spec, section)]


def named_symbols(spec: IssueSpec, retrieval: Retrieval) -> list[NamedSymbol]:
    """Issue-named components that resolve to exactly one definition (or to
    the accessors of one property).  Mappings to these get `named_in_issue`."""
    candidates = {c.stable_id: c for c in retrieval.candidates}
    texts = {c.text for c in spec.named_components}
    out: dict[str, NamedSymbol] = {}
    for ident in retrieval.identifiers:
        if ident.resolution != "resolved" or not ident.matches or ident.strength != "strong":
            continue
        if ident.text not in texts and ident.name not in texts:
            continue
        kept = [candidates[sid] for sid in ident.matches if sid in candidates]
        if not kept or len(kept) != len(ident.matches) or len({c.qname for c in kept}) != 1:
            continue
        for cand in kept:
            out[cand.stable_id] = NamedSymbol(text=ident.text, stable_id=cand.stable_id,
                                              qname=cand.qname, definition_role=cand.role)
    return [out[k] for k in sorted(out)]


def candidate_view(retrieval: Retrieval) -> list[dict]:
    view = []
    for cand in retrieval.candidates:
        why = "; ".join(f"{r.signal}: {r.detail}" for r in cand.reasons[:4])
        source = None
        if cand.source is not None:
            rows = cand.source.text.split("\n")
            source = "\n".join(f"{cand.source.start_line + i:>5}  {row}"
                               for i, row in enumerate(rows))
        view.append({"stable_id": cand.stable_id, "qname": cand.qname, "role": cand.role,
                     "file": cand.file, "start_line": cand.start_line,
                     "end_line": cand.end_line, "why": why, "source": source})
    return view


def ground(spec: IssueSpec, retrieval: Retrieval, settings: LLMSettings,
           transport: Callable | None = None) -> Grounding:
    items = spec_items(spec)
    named = named_symbols(spec, retrieval)
    prompt = grounding_prompt(items, spec.summary, [n.model_dump() for n in named],
                              candidate_view(retrieval))
    first = complete(prompt, system=GROUNDING_SYSTEM, prompt_version=GROUNDING_VERSION,
                     settings=settings, transport=transport)
    result, rejected, errors, notes = validate_grounding(_parse(first.text), items, retrieval, named)
    final, repaired = first, False
    if errors:
        second = complete(repair_prompt(prompt, first.text, errors), system=GROUNDING_SYSTEM,
                          prompt_version=GROUNDING_VERSION, settings=settings,
                          transport=transport, variant="repair-1")
        try:
            parsed = _parse(second.text)
        except ValueError:
            parsed = None
        if parsed is not None:
            result, rejected, errors, notes = validate_grounding(parsed, items, retrieval, named,
                                                                 final_round=True)
            final, repaired = second, True
    return Grounding(
        instance_id=spec.instance_id, named_symbols=named, items=result["items"],
        alternatives=result["alternatives"], rejected=rejected, notes=notes,
        provenance=GroundingProvenance(
            prompt_version=GROUNDING_VERSION, model=settings.model,
            reasoning_effort=settings.reasoning_effort, prompt_sha256=first.prompt_sha256,
            response_sha256=final.response_sha256, cached=first.cached and final.cached,
            repaired=repaired,
            issue_spec_sha256=canonical_sha256(spec.model_dump(mode="json")),
            retrieval_sha256=canonical_sha256(retrieval.model_dump(mode="json")),
        ),
    )


def _parse(text: str) -> dict:
    from intent_comparison.transport import extract_json
    value = extract_json(text)
    if not isinstance(value, dict):
        raise ValueError("the model did not return a JSON object")
    return value


def candidate_labels(retrieval: Retrieval) -> dict[str, str]:
    """`C1`.. `Cn` -> stable id, in prompt order.  Long stable ids are easy for a
    model to miscopy, so it may answer with the short label instead."""
    return {f"C{i}": c.stable_id for i, c in enumerate(retrieval.candidates, 1)}


def _resolve_ref(value, labels: dict[str, str]):
    """A candidate reference as the model wrote it -> stable id (or unchanged)."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    label = re.fullmatch(r"\[?\s*[Cc](\d+)\s*\]?", text)
    if label:
        return labels.get(f"C{int(label.group(1))}", text)
    return text


def _normalise_mapping(mapping, labels: dict[str, str]):
    if not isinstance(mapping, dict):
        return mapping
    out = dict(mapping)
    ref = out.pop("candidate", None)
    if ref is None:
        ref = out.get("stable_id")
    out["stable_id"] = _resolve_ref(ref, labels)
    return out


def validate_grounding(raw: dict, items: list[dict], retrieval: Retrieval,
                       named: list[NamedSymbol], final_round: bool = False):
    candidates = {c.stable_id: c for c in retrieval.candidates}
    labels = candidate_labels(retrieval)
    item_ids = [i["id"] for i in items]
    named_ids = {n.stable_id for n in named}
    rejected: list[RejectedItem] = []
    errors: list[str] = []
    notes = str(raw.get("notes", "") or "").strip()
    by_item: dict[str, ItemGrounding] = {}

    for entry in raw.get("items", []) or []:
        item_id = entry.get("item_id") if isinstance(entry, dict) else None
        if item_id not in item_ids:
            errors.append(f"unknown item_id {item_id!r}; use one of {', '.join(item_ids)}")
            rejected.append(RejectedItem(section="items", item=entry if isinstance(entry, dict)
                                         else {"value": entry}, reasons=["unknown item_id"]))
            continue
        grounding = by_item.setdefault(item_id, ItemGrounding(item_id=item_id))
        for written in entry.get("mappings", []) or []:
            mapping = _normalise_mapping(written, labels)
            reasons, downgraded = _check_mapping(mapping, candidates, final_round)
            if reasons:
                errors.append(f"{item_id} -> {mapping.get('stable_id', '?')}: " + " | ".join(reasons))
                rejected.append(RejectedItem(section=f"items.{item_id}",
                                             item=written if isinstance(written, dict)
                                             else {"value": written}, reasons=reasons))
                continue
            cand = candidates[mapping["stable_id"]]
            confidence = "possible" if downgraded else mapping["confidence"]
            source = "model"
            if mapping["role"] == "symptom_site" and on_issue_traceback(cand):
                confidence, source = "definite", "issue_traceback"
            if downgraded:
                notes = (notes + " " if notes else "") + \
                    f"[{item_id}] model-assigned 'definite' for {cand.qname} reduced to 'possible'."
            grounding.mappings.append(Mapping(
                stable_id=cand.stable_id, qname=cand.qname, role=mapping["role"],
                relationship=mapping["relationship"], confidence=confidence,
                reason=mapping["reason"].strip(),
                evidence=_evidence(cand, mapping.get("evidence_lines")),
                definition_role=cand.role, named_in_issue=cand.stable_id in named_ids,
                confidence_source=source,
            ))
        reason = entry.get("unresolved_reason")
        if reason and str(reason).strip().lower() not in {"null", "none", ""} and not grounding.mappings:
            grounding.unresolved_reason = str(reason).strip()

    for item_id in item_ids:
        grounding = by_item.setdefault(item_id, ItemGrounding(item_id=item_id))
        if not grounding.mappings and not grounding.unresolved_reason:
            grounding.unresolved_reason = "the grounding step did not connect this item to any candidate"

    alternatives = []
    for entry in raw.get("alternatives", []) or []:
        item_id = entry.get("item_id")
        options, reasons, dropped = [], [], []
        if item_id not in item_ids:
            reasons.append(f"unknown item_id {item_id!r}")
        for option in entry.get("options", []) or []:
            refs = option.get("candidates", option.get("stable_ids", [])) or []
            resolved = [_resolve_ref(ref, labels) for ref in refs]
            ids = sorted({sid for sid in resolved if sid in candidates})
            unknown = [ref for ref, sid in zip(refs, resolved) if sid not in candidates]
            if unknown:
                dropped.append(f"unknown candidates {unknown} dropped; use labels C1-C{len(labels)}")
            if ids and str(option.get("label", "")).strip():
                options.append(AlternativeOption(label=str(option["label"]).strip(),
                                                 stable_ids=ids,
                                                 rationale=str(option.get("rationale", "")).strip()))
        if len(options) < 2:
            reasons.append("an alternative needs at least two valid options")
        if dropped:
            # Reported (so the repair round can fix it), but one bad reference
            # does not throw away the options that are valid.
            errors.append(f"alternatives {item_id}: " + " | ".join(dropped))
        if reasons:
            errors.append(f"alternatives {item_id}: " + " | ".join(reasons))
            rejected.append(RejectedItem(section="alternatives", item=entry,
                                         reasons=dropped + reasons))
        else:
            if dropped:
                rejected.append(RejectedItem(section="alternatives.references", item=entry,
                                             reasons=dropped))
            alternatives.append(Alternative(item_id=item_id, options=options))

    ordered = [by_item[i] for i in item_ids]
    for grounding in ordered:
        grounding.mappings.sort(key=lambda m: (m.role, m.qname, m.stable_id))
    return {"items": ordered, "alternatives": alternatives}, rejected, errors, notes


def on_issue_traceback(cand) -> bool:
    """The issue's traceback runs through this definition: a frame resolved to
    it, or a quoted traceback line occurs here and nowhere else (weight 5)."""
    return any(r.signal == "traceback_frame"
               or (r.signal == "source_line_match" and r.weight >= 5.0)
               for r in cand.reasons)


def _check_mapping(mapping: dict, candidates: dict, final_round: bool) -> tuple[list[str], bool]:
    reasons, downgraded = [], False
    if not isinstance(mapping, dict):
        return ["mapping is not an object"], False
    if mapping.get("stable_id") not in candidates:
        reasons.append(f"{mapping.get('stable_id')!r} is not a candidate; use a label "
                       f"C1-C{len(candidates)} from the CANDIDATES list")
    if mapping.get("role") not in ROLES:
        reasons.append(f"role {mapping.get('role')!r} is not allowed")
    if mapping.get("relationship") not in RELATIONSHIPS:
        reasons.append(f"relationship {mapping.get('relationship')!r} is not allowed")
    confidence = mapping.get("confidence")
    if confidence == "definite":
        if final_round:
            downgraded = True
        else:
            reasons.append("only code may assign 'definite'; use possible or weak")
    elif confidence not in {"possible", "weak"}:
        reasons.append(f"confidence {confidence!r} is not allowed")
    if not str(mapping.get("reason", "")).strip():
        reasons.append("empty reason")
    lines = mapping.get("evidence_lines")
    cand = candidates.get(mapping.get("stable_id"))
    if lines not in (None, [], "") and cand is not None:
        span = _line_span(lines)
        if span is None:
            reasons.append(f"evidence_lines {lines!r} is not [start, end]")
        elif span != (0, 0) and not (cand.start_line <= span[0] <= span[1] <= cand.end_line):
            reasons.append(f"evidence_lines {lines} fall outside {cand.start_line}-{cand.end_line}")
    return reasons, downgraded


def _line_span(lines) -> tuple[int, int] | None:
    """[start, end], a single line [n] or n -> (start, end); None if unusable."""
    try:
        if isinstance(lines, (int, str)):
            n = int(lines)
            return n, n
        if isinstance(lines, (list, tuple)) and lines:
            start = int(lines[0])
            end = int(lines[1]) if len(lines) > 1 else start
            return (start, end) if start <= end else None
    except (TypeError, ValueError):
        return None
    return None


def _evidence(cand, lines) -> SourceExcerpt | None:
    if cand.source is None or lines in (None, [], ""):
        return None
    span = _line_span(lines)
    if span is None or span == (0, 0):
        return None
    start, end = span
    rows = cand.source.text.split("\n")
    first = cand.source.start_line
    chosen = rows[max(0, start - first): max(0, end - first + 1)]
    if not chosen:
        return None
    return SourceExcerpt(file=cand.file, start_line=start, end_line=start + len(chosen) - 1,
                         text="\n".join(chosen), truncated=False)
