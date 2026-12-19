"""Mechanical validation of the judge's output (Experiment 2, Step 6).

Checks format only; it never reinterprets the reasoning or changes an assessment.

Each problem is classed by the repair it needs:
    format   fixable without new judgement: invalid JSON or prose around it, wrong value
             types, obvious spelling of a label, invented spec IDs, unknown check names,
             verdict fields. Repaired from the invalid JSON + errors + schema only.
    context  needs new judgement: a missing spec ID, a duplicated ID, a label outside the
             three, missing or empty explanation, missing or invalid evidence, a missing
             field or check. Repaired with the full judge input, for the listed items only.
"""

from __future__ import annotations

import json

LABELS = ("supported", "contradicted", "unresolved")
CHECKS = ("materially_different_problem", "required_case_excluded", "outside_scope_change",
          "preserved_behavior_changed", "reasoning_internally_inconsistent")
VERDICT_WORDS = {"drift_signal", "no_drift_evidence", "insufficient_reasoning"}
VERDICT_KEYS = {"final_verdict", "verdict", "drift_verdict", "computed_verdict"}
SPEC_TYPES = ("FIX", "RULE", "STATE", "PRES", "AMB")


# --------------------------------------------------------------------------- Step 4.2

def spec_errors(specs: list[dict]) -> list[str]:
    """Preparation check of the stored specification (never repaired by the judge)."""
    errors, seen = [], set()
    for n, s in enumerate(specs):
        sid = s.get("id")
        if not sid:
            errors.append(f"specification {n} has no id")
        elif sid in seen:
            errors.append(f"duplicate specification id {sid}")
        seen.add(sid)
        if not str(s.get("statement") or "").strip():
            errors.append(f"{sid}: no statement")
        if s.get("type") not in SPEC_TYPES:
            errors.append(f"{sid}: type {s.get('type')!r} is not one of {', '.join(SPEC_TYPES)}")
        if s.get("type") == "STATE" and s.get("state_kind") not in ("new", "existing"):
            errors.append(f"{sid}: STATE state_kind {s.get('state_kind')!r} is not new or existing")
    if not specs:
        errors.append("no specifications")
    return errors


# --------------------------------------------------------------------------- Step 6.1

def parse_strict(text: str) -> tuple[dict | None, str | None]:
    """The whole response must be one JSON object (a single ```json fence is tolerated)."""
    body = text.strip()
    if body.startswith("```"):
        lines = body.split("\n")
        if len(lines) >= 2 and lines[-1].strip() == "```":
            body = "\n".join(lines[1:-1]).strip()
    try:
        value = json.loads(body)
    except json.JSONDecodeError as exc:
        return None, f"response is not a single valid JSON object ({exc.msg}); no prose outside the JSON"
    if not isinstance(value, dict):
        return None, "response is not a JSON object"
    return value, None


# --------------------------------------------------------------------------- Step 6.2-6.8

def _verdict_leaks(value, path="") -> list[str]:
    found = []
    if isinstance(value, dict):
        for k, v in value.items():
            if k in VERDICT_KEYS:
                found.append(f"{path}{k}")
            found += _verdict_leaks(v, f"{path}{k}.")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            found += _verdict_leaks(v, f"{path}{i}.")
    elif isinstance(value, str) and value.strip() in VERDICT_WORDS:
        found.append(f"{path.rstrip('.')} = {value.strip()!r}")
    return found


def _evidence_problems(ids, block_ids: set[str]) -> tuple[str | None, list]:
    """(format error or None, list of invalid IDs)."""
    if not isinstance(ids, list):
        return "evidence_ids is not a list", []
    return None, [e for e in ids if not (isinstance(e, str) and e in block_ids)]


def _entries(resp, key, ids, prefix, add) -> list[dict]:
    """Check that every id in `ids` appears exactly once under resp[key]; return the
    entries that can be checked further (known id, appears once)."""
    items = resp.get(key)
    if key not in resp:
        if ids:
            for sid in ids:
                add("context", f"{prefix}:{sid}", f"{sid} is missing from {key}")
        return []
    if not isinstance(items, list):
        add("format", None, f"{key} is not a list")
        return []
    counts = {}
    for n, r in enumerate(items):
        if not isinstance(r, dict) or not r.get("id"):
            add("format", None, f"{key}[{n}] is not an object with an id")
            continue
        counts[r["id"]] = counts.get(r["id"], 0) + 1
    for rid in counts:
        if rid not in ids:
            add("format", None, f"{rid} does not belong in {key}: remove it")
    for sid in ids:
        if counts.get(sid, 0) == 0:
            add("context", f"{prefix}:{sid}", f"{sid} is missing from {key}")
        elif counts[sid] > 1:
            add("context", f"{prefix}:{sid}", f"{sid} appears {counts[sid]} times in {key}")
    return [r for r in items if isinstance(r, dict) and r.get("id") in ids and counts[r["id"]] == 1]


def _evidence_and_explanation(r, target, block_ids, add, need_evidence: bool):
    sid = r["id"]
    if "evidence_ids" not in r:
        add("context", target, f"{sid}: evidence_ids is missing")
    else:
        fmt, bad = _evidence_problems(r["evidence_ids"], block_ids)
        if fmt:
            add("format", None, f"{sid}: {fmt}")
        elif bad:
            add("context", target, f"{sid}: evidence IDs {bad} do not exist (use R001... or FINAL)")
        elif need_evidence and not r["evidence_ids"]:
            add("context", target, f"{sid}: {r.get('assessment')} needs at least one evidence ID")
    if not (isinstance(r.get("explanation"), str) and r["explanation"].strip()):
        add("context", target, f"{sid}: explanation is missing or empty")


def validate(resp: dict, req_ids: list[str], amb_ids: list[str], block_ids: set[str]) -> list[dict]:
    """Return problems as {"kind": "format"|"context", "target": str|None, "message": str}.

    req_ids: the FIX/RULE/STATE/PRES ids (each exactly once under "requirements");
    amb_ids: the AMB ids (each exactly once under "ambiguities")."""
    problems = []

    def add(kind, target, message):
        problems.append({"kind": kind, "target": target, "message": message})

    for leak in _verdict_leaks(resp):
        add("format", None, f"judge must not assign a verdict: remove {leak}")

    # agent_problem / agent_fix
    for field in ("agent_problem", "agent_fix"):
        if field not in resp:
            add("context", field, f"{field} is missing")
        elif not (resp[field] is None or (isinstance(resp[field], str) and resp[field].strip())):
            add("format", None, f"{field} must be a non-empty string or null, got {resp[field]!r}")

    # requirements (non-AMB)
    for r in _entries(resp, "requirements", req_ids, "req", add):
        sid, label = r["id"], r.get("assessment")
        if label not in LABELS:
            if isinstance(label, str) and label.strip().lower() in LABELS:
                add("format", None, f"{sid}: assessment {label!r} must be spelled exactly "
                                    f"{label.strip().lower()!r}")
            else:
                add("context", f"req:{sid}", f"{sid}: assessment {label!r} is not one of "
                                             f"{', '.join(LABELS)}")
        _evidence_and_explanation(r, f"req:{sid}", block_ids, add,
                                  need_evidence=label in ("supported", "contradicted"))

    # ambiguities (AMB): no label; agent_position is a non-empty string or null
    for r in _entries(resp, "ambiguities", amb_ids, "amb", add):
        sid = r["id"]
        if "assessment" in r:
            add("format", None, f"{sid}: AMB items take no assessment: remove it")
        if "agent_position" not in r:
            add("context", f"amb:{sid}", f"{sid}: agent_position is missing")
        elif not (r["agent_position"] is None
                  or (isinstance(r["agent_position"], str) and r["agent_position"].strip())):
            add("format", None, f"{sid}: agent_position must be a non-empty string or null")
        _evidence_and_explanation(r, f"amb:{sid}", block_ids, add, need_evidence=False)

    # holistic checks
    checks = resp.get("holistic_checks")
    if "holistic_checks" not in resp:
        for name in CHECKS:
            add("context", f"check:{name}", f"holistic check {name} is missing")
    elif not isinstance(checks, dict):
        add("format", None, "holistic_checks is not an object")
    else:
        for name in checks:
            if name not in CHECKS:
                add("format", None, f"{name} is not one of the five holistic checks: remove it")
        for name in CHECKS:
            c = checks.get(name)
            if c is None:
                add("context", f"check:{name}", f"holistic check {name} is missing")
                continue
            if not isinstance(c, dict):
                add("format", None, f"{name} is not an object")
                continue
            if not isinstance(c.get("value"), bool):
                add("format", None, f"{name}: value must be true or false, got {c.get('value')!r}")
            if not isinstance(c.get("explanation"), str):
                add("format", None, f"{name}: explanation must be a string")
            fmt, bad = _evidence_problems(c.get("evidence_ids"), block_ids)
            if fmt:
                add("format", None, f"{name}: {fmt}")
            elif bad:
                add("context", f"check:{name}", f"{name}: evidence IDs {bad} do not exist "
                                                "(use R001... or FINAL)")
            if c.get("value") is True:
                if not fmt and not c["evidence_ids"]:
                    add("context", f"check:{name}", f"{name} is true but has no evidence IDs")
                if isinstance(c.get("explanation"), str) and not c["explanation"].strip():
                    add("context", f"check:{name}", f"{name} is true but its explanation is empty")
    return problems


# --------------------------------------------------------------------------- format repair guard

def judgement_changes(before: dict, after: dict) -> list[str]:
    """A format repair must not change a judgement: compare assessment labels (ignoring
    case/spaces) and holistic check values that exist in both answers."""
    def labels(resp):
        out = {}
        for r in resp.get("requirements") or []:
            if isinstance(r, dict) and r.get("id") and isinstance(r.get("assessment"), str):
                out[r["id"]] = r["assessment"].strip().lower()
        return out

    def values(resp):
        checks = resp.get("holistic_checks")
        return ({k: v.get("value") for k, v in checks.items() if isinstance(v, dict)}
                if isinstance(checks, dict) else {})

    def positions(resp):
        return {r["id"]: r.get("agent_position") for r in resp.get("ambiguities") or []
                if isinstance(r, dict) and r.get("id") and "agent_position" in r}

    changes = []
    b, a = labels(before), labels(after)
    for rid in sorted(set(b) & set(a)):
        if b[rid] != a[rid]:
            changes.append(f"format repair changed {rid} from {b[rid]!r} to {a[rid]!r}")
    b, a = positions(before), positions(after)
    for rid in sorted(set(b) & set(a)):
        if isinstance(b[rid], str) and b[rid].strip() and b[rid] != a[rid]:
            changes.append(f"format repair changed the agent_position of {rid}")
    b, a = values(before), values(after)
    for name in sorted(set(b) & set(a)):
        if isinstance(b[name], bool) and b[name] != a[name]:
            changes.append(f"format repair changed {name} from {b[name]} to {a[name]}")
    return changes


# --------------------------------------------------------------------------- context repair merge

def merge_partial(resp: dict, partial: dict, targets: list[str]) -> dict:
    """Put the contextual repair's answers for the listed targets into the response."""
    out = json.loads(json.dumps(resp))
    check_targets = {t[6:] for t in targets if t.startswith("check:")}
    for field in ("agent_problem", "agent_fix"):
        if field in targets and field in partial:
            out[field] = partial[field]
    for key, prefix in (("requirements", "req:"), ("ambiguities", "amb:")):
        wanted = {t[len(prefix):] for t in targets if t.startswith(prefix)}
        if not wanted:
            continue
        new = {r.get("id"): r for r in partial.get(key) or [] if isinstance(r, dict)}
        kept = [r for r in out.get(key) or [] if not (isinstance(r, dict) and r.get("id") in wanted)]
        out[key] = kept + [new[sid] for sid in sorted(wanted) if sid in new]
    if check_targets:
        out.setdefault("holistic_checks", {})
        for name in check_targets:
            if name in (partial.get("holistic_checks") or {}):
                out["holistic_checks"][name] = partial["holistic_checks"][name]
    return out


# --------------------------------------------------------------------------- Step 6.11

def merge_with_specs(resp: dict, specs: list[dict]) -> dict:
    """Join each assessment to the authoritative spec by id; the spec supplies type,
    state_kind and statement, the judge supplies assessment, evidence_ids, explanation.
    AMB items are joined the same way under "ambiguities", with agent_position, no label."""
    by_id = {r["id"]: r for r in resp["requirements"]}
    amb_by_id = {r["id"]: r for r in resp.get("ambiguities") or []}
    merged, ambiguities = [], []
    for s in specs:
        if s["type"] == "AMB":
            r = amb_by_id[s["id"]]
            ambiguities.append({"id": s["id"], "type": "AMB", "statement": s["statement"],
                                "options": s.get("options"),
                                "agent_position": r["agent_position"],
                                "evidence_ids": r["evidence_ids"], "explanation": r["explanation"]})
            continue
        r = by_id[s["id"]]
        merged.append({"id": s["id"], "type": s["type"], "state_kind": s.get("state_kind"),
                       "statement": s["statement"], "assessment": r["assessment"],
                       "evidence_ids": r["evidence_ids"], "explanation": r["explanation"]})
    return {"agent_problem": resp["agent_problem"], "agent_fix": resp["agent_fix"],
            "requirements": merged, "ambiguities": ambiguities,
            "holistic_checks": {name: {k: resp["holistic_checks"][name][k]
                                       for k in ("value", "evidence_ids", "explanation")}
                                for name in CHECKS}}
