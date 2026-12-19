"""The units both patches are scored on, listed by code.

A unit is something either patch touches, matched across the two patches by a
stable key, plus every scored requirement of the issue:

  requirement  Stage 1 REQ item (weight 2)        key: REQ id
  change       a behavioural edit (definition or   key: edit `site`
               file-level statement) (weight 1)
  attribute    a changed state slot (weight 1)     key: `slot`
  signature    a contract change (weight 1)        key: (kind, symbol, detail)

Not units (they do not change what the code does when it runs):
  - documentation-/formatting-only edits (change_condition non_behavioural);
  - type-annotation-only contract changes (parameter/return annotations);
  - an edit with no runtime effect added or removed whose only contract
    changes are type annotations.
"""

from __future__ import annotations

from scope_analysis.stage3.packet import scored_ids

ARMS = ("gold", "candidate")
WEIGHTS = {"requirement": 2, "change": 1, "attribute": 1, "signature": 1}
ANNOTATION_KINDS = {"parameter_annotation_changed", "return_annotation_changed"}


def annotation_only(edit: dict, contracts: list[dict]) -> bool:
    """No runtime effect added/removed, no condition change, and every contract
    change of this edit is a type annotation (at least one)."""
    total = edit.get("effects_total") or {}
    own = [c["kind"] for c in contracts if c.get("edit") == edit["id"]]
    return (not total.get("added") and not total.get("removed")
            and not edit.get("new_conditions") and not edit.get("removed_conditions")
            and bool(own) and all(k in ANNOTATION_KINDS for k in own))


def _short(qname: str | None, keep: int = 3) -> str:
    return ".".join(qname.split(".")[-keep:]) if qname else "?"


def build_units(issue: dict, patches: dict) -> list[dict]:
    """patches: {"gold": summary["patch"], "candidate": summary["patch"]}."""
    units: list[dict] = []
    for req in issue["requirements"]:
        if req["id"] not in scored_ids(issue):
            continue
        refs = {arm: [r for r in patches[arm].get("requirements_reached", {}).get(req["id"], [])]
                for arm in ARMS}
        units.append({"kind": "requirement", "key": req["id"], "label": req["statement"],
                      "weight": WEIGHTS["requirement"], "refs": refs, "details": {}})

    keyed: dict[tuple, dict] = {}

    def add(kind, key, label, arm, ref, detail):
        unit = keyed.setdefault((kind, key), {
            "kind": kind, "key": key if isinstance(key, str) else "|".join(map(str, key)),
            "label": label, "weight": WEIGHTS[kind],
            "refs": {a: [] for a in ARMS}, "details": {a: [] for a in ARMS}})
        unit["refs"][arm].append(ref)
        unit["details"][arm].append(detail)

    for arm in ARMS:
        patch = patches[arm]
        for e in patch["edits"]:
            if e.get("change_condition") == "non_behavioural" \
                    or annotation_only(e, patch["contracts"]):
                continue
            if e["kind"] == "definition":
                label = f"{_short(e['qname'])} ({e.get('definition_role') or 'definition'})"
            else:
                label = f"{e['file']} (file level: {', '.join(e.get('statement_kinds') or [])})"
            add("change", e["site"], label, arm, e["id"],
                {"placement": e["placement"], "change_condition": e.get("change_condition"),
                 "change": e.get("change")})
        for s in patch["state"]:
            add("attribute", s["slot"], s["slot"], arm, s["id"],
                {"exists_in_base": s.get("exists_in_base"),
                 "owner_confidence": s.get("owner_confidence")})
        for c in patch["contracts"]:
            if c["kind"] in ANNOTATION_KINDS:
                continue
            add("signature", (c["kind"], c["symbol"], c.get("detail")),
                f"{c['kind']} {_short(c['symbol'])} {c.get('detail') or ''}".strip(), arm, c["id"],
                {"public": c.get("public")})

    order = {"change": 1, "attribute": 2, "signature": 3}
    units += sorted(keyed.values(), key=lambda u: (order[u["kind"]], u["key"]))
    for n, unit in enumerate(units, 1):
        unit["id"] = f"U{n}"
    return units
