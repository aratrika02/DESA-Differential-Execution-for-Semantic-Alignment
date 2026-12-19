"""Stage 1.7: compile the expected-scope model.  Deterministic -- no model.

It records where the issue's behaviour lives in the base commit.  It does not
say what a patch must edit: a location is "associated with REQ-1", never
"must be modified".
"""

from __future__ import annotations

from .grounding import canonical_sha256
from .schema import ConditionalChange, ExpectedScope, Grounding, IssueSpec, Retrieval, ScopeEntry

POLICY = (
    "Locations are base-commit code associated with each issue item. They "
    "describe where the requested behaviour lives, not edits a patch must make. "
    "A patch that implements an item at another listed alternative is a "
    "redistribution of scope, not drift. 'definite' is reserved for symptom sites "
    "the issue's own traceback passes through; named_in_issue marks symbols the "
    "issue names exactly, whatever their role. A conditional change is a location "
    "that may change for the issue's trigger but must keep its other behaviour."
)
IMPLEMENTING_ROLES = ("likely_implementation", "allowed_supporting")
_RANK = {"definite": 0, "possible": 1, "weak": 2}


def compile_expected_scope(spec: IssueSpec, retrieval: Retrieval, grounding: Grounding,
                           issue_repo: str, base_commit: str) -> ExpectedScope:
    candidates = {c.stable_id: c for c in retrieval.candidates}
    buckets: dict[str, dict[str, dict]] = {}
    for item in grounding.items:
        for mapping in item.mappings:
            slot = buckets.setdefault(mapping.role, {}).setdefault(mapping.stable_id, {
                "item_ids": set(), "relationships": set(), "reasons": [],
                "confidence": mapping.confidence, "named": False,
            })
            slot["named"] = slot["named"] or mapping.named_in_issue
            slot["item_ids"].add(item.item_id)
            slot["relationships"].add(mapping.relationship)
            if mapping.reason not in slot["reasons"]:
                slot["reasons"].append(mapping.reason)
            if _RANK[mapping.confidence] < _RANK[slot["confidence"]]:
                slot["confidence"] = mapping.confidence

    def entries(role: str) -> list[ScopeEntry]:
        out = []
        for sid, slot in buckets.get(role, {}).items():
            cand = candidates[sid]
            out.append(ScopeEntry(
                stable_id=sid, qname=cand.qname, definition_role=cand.role,
                named_in_issue=slot["named"], file=cand.file,
                start_line=cand.start_line, end_line=cand.end_line, public=cand.public,
                item_ids=sorted(slot["item_ids"]), relationships=sorted(slot["relationships"]),
                confidence=slot["confidence"], reasons=slot["reasons"][:3],
            ))
        return sorted(out, key=lambda e: (_RANK[e.confidence], e.qname, e.stable_id))

    statements = {item.id: item.statement for section in
                  ("requirements", "triggers", "expected_outcomes",
                   "preservation_requirements", "observed_failures")
                  for item in getattr(spec, section)}
    unresolved = [{"item_id": g.item_id, "statement": statements.get(g.item_id, ""),
                   "reason": g.unresolved_reason}
                  for g in grounding.items if not g.mappings]
    all_mappings = [m for g in grounding.items for m in g.mappings]
    conditional = conditional_changes(buckets, candidates)
    scope = ExpectedScope(
        instance_id=spec.instance_id, repo=issue_repo, base_commit=base_commit,
        policy=POLICY, summary=spec.summary,
        required_behaviors=spec.requirements + spec.expected_outcomes,
        trigger_conditions=spec.triggers,
        preservation_requirements=spec.preservation_requirements,
        observed_failures=spec.observed_failures,
        named_symbols=grounding.named_symbols,
        required_surfaces=entries("entry_point"),
        likely_implementation_locations=entries("likely_implementation"),
        allowed_supporting_scope=entries("allowed_supporting"),
        protected_scope=entries("protected"),
        symptom_sites=entries("symptom_site"),
        conditional_changes=conditional,
        alternative_implementation_locations=grounding.alternatives,
        unresolved_requirements=unresolved,
        ambiguities=spec.ambiguities,
        coverage={
            "items": len(grounding.items),
            "items_grounded": sum(1 for g in grounding.items if g.mappings),
            "items_unresolved": len(unresolved),
            "mappings": len(all_mappings),
            "mappings_by_confidence": _count(m.confidence for m in all_mappings),
            "mappings_by_role": _count(m.role for m in all_mappings),
            "candidates_available": len(retrieval.candidates),
            "candidates_used": len({m.stable_id for m in all_mappings}),
            "named_symbols": len(grounding.named_symbols),
            "conditional_changes": len(conditional),
            "spec_items_rejected": len(spec.rejected),
            "grounding_items_rejected": len(grounding.rejected),
            "ambiguities": len(spec.ambiguities),
            "issue_seeded_codeql": retrieval.codeql_status,
        },
        provenance={
            "inputs": ["problem_statement", "base_commit_repository"],
            "issue_spec_sha256": canonical_sha256(spec.model_dump(mode="json")),
            "retrieval_sha256": canonical_sha256(retrieval.model_dump(mode="json")),
            "grounding_sha256": canonical_sha256(grounding.model_dump(mode="json")),
            "issue_spec_prompt": spec.provenance.prompt_version,
            "grounding_prompt": grounding.provenance.prompt_version,
            "models": sorted({spec.provenance.model, grounding.provenance.model}),
        },
    )
    return scope


def conditional_changes(buckets: dict, candidates: dict) -> list[ConditionalChange]:
    """Locations mapped both as somewhere to implement the change and as
    protected.  Not a contradiction: the code may change for the trigger and
    must keep doing what it does otherwise."""
    protected = buckets.get("protected", {})
    out = []
    for sid in sorted(protected):
        allowed: set[str] = set()
        for role in IMPLEMENTING_ROLES:
            if sid in buckets.get(role, {}):
                allowed |= buckets[role][sid]["item_ids"]
        if not allowed:
            continue
        linked = set(allowed) | protected[sid]["item_ids"]
        for slots in buckets.values():
            if sid in slots:
                linked |= slots[sid]["item_ids"]
        triggers = sorted(i for i in linked if i.startswith("TRIG-"))
        must_preserve = sorted(protected[sid]["item_ids"])
        cand = candidates[sid]
        if triggers:
            note = (f"may change only for {', '.join(triggers)}; must keep "
                    f"{', '.join(must_preserve)} for everything else")
        else:
            note = ("trigger unclear: no TRIG item is linked to this location, so the "
                    f"condition for changing it is not stated; must keep {', '.join(must_preserve)}")
        out.append(ConditionalChange(
            stable_id=sid, qname=cand.qname, definition_role=cand.role,
            change_allowed_for=sorted(allowed), trigger_items=triggers,
            must_preserve=must_preserve, trigger_clear=bool(triggers), note=note,
        ))
    return out


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))
