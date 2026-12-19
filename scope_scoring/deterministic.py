"""Variant D: fixed rules score every unit for each patch (comparison only).

Per unit and patch, 1.0 = within what the issue needs or not touched:

  requirement  1.0 if the Stage 3 rule counts it covered, else 0.0
  change       a patch that does not touch the unit: 1.0
               in_scope / in_scope_nested / new_code_supporting / file_level: 1.0
               connected / outside_but_issue_linked: 0.75
               outside_unlinked / new_code_unlinked: 0.0
               then -0.5 for each other rule flag on that edit (removed condition,
               always-on protected change, unconditional change at a
               trigger-only location), floored at 0
  attribute    1.0, or 0.5 when the patch introduces it (did not exist in the
               base) with a definite/possible owner
  signature    1.0, or 0.75 when the changed symbol is public

In-scope edits at different locations are often listed alternatives for the
same requirement (django-14434), so for in-scope change units D scores the
location 1.0 for both patches and moves those edits' flags into one extra unit,
IN-SCOPE-EXTRA (weight 1): 1.0 - 0.5 per flag, floored at 0.

The weights are fixed guesses, written down before any result.
"""

from __future__ import annotations

from scope_analysis.stage3.rules import coverage, extra_scope

from .units import ARMS

IN_SCOPE_PLACEMENTS = {"in_scope", "in_scope_nested", "new_code_supporting", "file_level"}
PLACEMENT_SCORE = {"in_scope": 1.0, "in_scope_nested": 1.0, "new_code_supporting": 1.0,
                   "file_level": 1.0, "connected": 0.75, "outside_but_issue_linked": 0.75,
                   "outside_unlinked": 0.0, "new_code_unlinked": 0.0}
PLACEMENT_FLAGS = {"edit outside the issue scope with no link to it",
                   "new code not used by anything in scope",
                   "introduces attributes the base code never had"}   # counted elsewhere


def _flags(summary: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in extra_scope(summary):
        if item["why"] in PLACEMENT_FLAGS:
            continue
        counts[item["edit"]] = counts.get(item["edit"], 0) + 1
    return counts


def score_units(issue: dict, patches: dict, units: list[dict]) -> dict:
    """Returns {"units": [{id, gold, candidate}], "in_scope_extra": {...}}."""
    flags = {arm: _flags(patches[arm]) for arm in ARMS}
    cov = {arm: coverage(issue, patches[arm]) for arm in ARMS}
    in_scope_flags = {arm: 0 for arm in ARMS}
    rows = []
    for unit in units:
        scores = {}
        for arm in ARMS:
            refs, details = unit["refs"][arm], unit["details"].get(arm, [])
            if unit["kind"] == "requirement":
                scores[arm] = 1.0 if cov[arm].get(unit["key"]) else 0.0
            elif not refs:
                scores[arm] = 1.0
            elif unit["kind"] == "change":
                values = []
                for ref, d in zip(refs, details):
                    n = flags[arm].get(ref, 0)
                    if d["placement"] in IN_SCOPE_PLACEMENTS:
                        in_scope_flags[arm] += n
                        values.append(1.0)
                    else:
                        values.append(max(0.0, PLACEMENT_SCORE.get(d["placement"], 0.75) - 0.5 * n))
                scores[arm] = min(values)
            elif unit["kind"] == "attribute":
                new = any(d.get("exists_in_base") is False
                          and d.get("owner_confidence") in {"definite", "possible"} for d in details)
                scores[arm] = 0.5 if new else 1.0
            else:   # signature
                scores[arm] = 0.75 if any(d.get("public") for d in details) else 1.0
        rows.append({"id": unit["id"], "weight": unit["weight"], **scores})
    extra = {arm: max(0.0, 1.0 - 0.5 * in_scope_flags[arm]) for arm in ARMS}
    rows.append({"id": "IN-SCOPE-EXTRA", "weight": 1, **extra})
    return {"units": rows, "in_scope_flags": in_scope_flags}
