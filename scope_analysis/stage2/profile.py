"""Stage 2.11-2.13: compile one patch's scope profile.

`profile_patch` is ARM-BLIND: it receives a base tree, a patched tree and the
Stage 0 evidence for that pair, and nothing that says which arm it is.  Gold
and candidate therefore go through literally the same function, and the swap
test (same patch, other label -> identical profile) holds by construction.
"""

from __future__ import annotations

from pathlib import Path

from ..stage1.symbols import SymbolIndex
from .contracts import contract_changes
from .effects import site_effects
from .exposure import build_exposure
from .footprint import build_footprint
from .skips import skipped_implementations
from .sources import Sources
from .state import attribute_surfaces, changed_slots, slot_users

PROFILE_SCHEMA_VERSION = "1"
IMPORT_KINDS = {"import_added", "import_removed"}
RETURN_EXCEPTION_KINDS = {"return", "yield", "raise", "catch"}
STRIP_FROM_STAGE0 = {"arm"}


def profile_patch(*, instance_id: str, stage0: dict, base_root: Path, patched_root: Path,
                  base_facts, patched_facts, profile, documents: list[dict] | None = None) -> dict:
    stage0 = {k: v for k, v in stage0.items() if k not in STRIP_FROM_STAGE0}
    from scope_analysis.stage0 import classify_file
    base_index = SymbolIndex.from_facts(base_facts)
    patched_index = SymbolIndex.from_facts(patched_facts)
    base = Sources(Path(base_root))
    patched = Sources(Path(patched_root))

    footprint = build_footprint(stage0, base_index, patched_index, patched)
    sites_by_id = {s["id"]: s for s in footprint["sites"]}
    contracts, contract_gaps = contract_changes(footprint, base, patched, base_index, patched_index)
    imports = [c for c in contracts if c["kind"] in IMPORT_KINDS]
    contracts = [c for c in contracts if c["kind"] not in IMPORT_KINDS]
    records, effect_gaps = site_effects(footprint, base, patched)
    slots = changed_slots(records, sites_by_id)
    edited_ids = {s["id"] for s in footprint["sites"] if s["kind"] == "definition"}
    role_of = lambda f: classify_file(f, profile)[0]  # noqa: E731
    slot_users(slots, base_index, base, edited_ids, role_of)
    surfaces = slot_users(attribute_surfaces(footprint, contracts), base_index, base,
                          edited_ids, role_of)
    exposure, exposure_gaps = build_exposure(stage0, footprint, slots, contracts,
                                             base_index, patched_index, base, patched,
                                             edited_ids, role_of)
    skipped = skipped_implementations(records, footprint, patched_index)
    exposure["attribute_users"] = surfaces
    exposure["breadth"]["attribute_users_by_confidence"] = {
        c: sum(s["users"].get("definitions_by_confidence", {}).get(c, 0) for s in surfaces)
        for c in ("definite", "possible", "weak")}
    traced = {sid for s in surfaces if s["users"].get("status") == "searched" for sid in s["sites"]}

    change_conditions = [{k: r[k] for k in ("site", "symbol", "file", "change_condition",
                                            "reason", "new_conditions", "removed_conditions")}
                         for r in records]
    effects = [{"site": r["site"], "symbol": r["symbol"],
                "added": r["effects_added"], "removed": r["effects_removed"],
                **({"total": r["effects_total"]} if "effects_total" in r else {})}
               for r in records if r["effects_added"] or r["effects_removed"]]
    control = []
    for r in records:
        for which, conditions, pool in (("added", r["new_conditions"], r["effects_added"]),
                                        ("removed", r["removed_conditions"], r["effects_removed"])):
            for condition in conditions:
                controlled = [e for e in pool
                              if any(g["condition"] == condition for g in e["guards"])]
                control.append({
                    "site": r["site"], "symbol": r["symbol"], "condition": condition,
                    "change": f"condition_{which}",
                    "controls": [_controlled(e, condition) for e in controlled],
                })
    returns_exceptions = [
        {"site": r["site"], "symbol": r["symbol"], "change": change, **_effect_core(e)}
        for r in records for change, pool in (("added", r["effects_added"]),
                                              ("removed", r["effects_removed"]))
        for e in pool if e["kind"] in RETURN_EXCEPTION_KINDS]
    calls = {"added": [], "removed": []}
    for r in records:
        for change, pool in (("added", r["effects_added"]), ("removed", r["effects_removed"])):
            for e in pool:
                if e["kind"] == "call":
                    calls[change].append({"site": r["site"], "symbol": r["symbol"],
                                          "callee": e["callee"], "arguments": e.get("arguments"),
                                          "guarded": bool(e["guards"]),
                                          "confidence": "possible"})
    gaps = [_gap(g, "stage0") for g in stage0.get("coverage", {}).get("gaps", [])] + \
        [_gap(g, "stage2") for g in contract_gaps + effect_gaps + exposure_gaps]
    for gap in gaps:
        # Stage 0 could not see attribute-style use of an edited property or
        # class setting; Stage 2 traces it by name (exposure.attribute_users).
        if gap["kind"] == "attribute_users_not_traced" and gap.get("stable_id") in traced:
            gap["addressed_by"] = "exposure_surface.attribute_users (name-based)"
    gaps.sort(key=lambda g: (g["source"], g["kind"], str(g.get("site") or g.get("stable_id")
                                                         or g.get("file") or "")))
    claims = sorted(({"symbol": d["subject"]["qname"], "file": d["subject"]["span"]["file"],
                      "doc_type": d["attrs"].get("doc_type"), "status": d["attrs"].get("status"),
                      "text": d["attrs"].get("text"),
                      "evidence_role": "claimed_intent_not_behaviour"}
                     for d in (documents or []) if d.get("attrs", {}).get("status") != "unchanged"),
                    key=lambda c: (c["file"], c["symbol"], c["text"] or ""))
    artifacts = sorted(({k: a.get(k) for k in ("path", "role", "change", "verification_status",
                                               "evidence_role") if a.get(k) is not None}
                        for a in stage0.get("changed_artifacts", [])),
                       key=lambda a: a["path"])
    counts = {
        **footprint["counts"],
        "contract_changes": len(contracts),
        "public_contract_changes": sum(1 for c in contracts if c.get("public")),
        "change_conditions": _count(r["change_condition"] for r in records),
        "effects_added": sum(len(r["effects_added"]) for r in records),
        "effects_removed": sum(len(r["effects_removed"]) for r in records),
        "conditions_added": sum(len(r["new_conditions"]) for r in records),
        "conditions_removed": sum(len(r["removed_conditions"]) for r in records),
        "changed_slots": len(slots),
        "calls_added": len(calls["added"]),
        "calls_removed": len(calls["removed"]),
        "imports_added": sum(1 for i in imports if i["kind"] == "import_added"),
        "imports_removed": sum(1 for i in imports if i["kind"] == "import_removed"),
        "artifacts": len(artifacts),
        "claims": len(claims),
        "coverage_gaps": len(gaps),
        "skipped_implementations": len(skipped),
    }
    return {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "instance_id": instance_id,
        "edit_footprint": footprint,
        "contract_changes": contracts,
        "change_conditions": change_conditions,
        "behavioral_effects": effects,
        "state_changes": slots,
        "control_changes": control,
        "return_and_exception_changes": returns_exceptions,
        "dependency_changes": {"calls_added": calls["added"], "calls_removed": calls["removed"],
                               "imports": imports},
        "exposure_surface": exposure,
        "skipped_implementations": skipped,
        "changed_artifacts": artifacts,
        "claims": claims,
        "coverage": {
            "status": "complete" if not [g for g in gaps if "addressed_by" not in g]
            else "partial",
            "call_graph": stage0.get("coverage", {}).get("codeql_status"),
            "gaps": gaps,
            "note": "a missing fact is not proof that no effect exists",
        },
        "summary_counts": counts,
    }


def _effect_core(effect: dict) -> dict:
    return {k: v for k, v in effect.items() if k not in {"owner", "owner_confidence"}}


def _controlled(effect: dict, condition: str) -> dict:
    sense = next(g["sense"] for g in effect["guards"] if g["condition"] == condition)
    core = {k: effect[k] for k in ("kind", "target", "callee", "value", "exception", "attribute",
                                   "owner") if effect.get(k) is not None}
    return {**core, "guard_sense": sense}


def _gap(gap: dict, source: str) -> dict:
    return {"source": source, **gap}


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))
