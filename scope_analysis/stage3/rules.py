"""Stage 3D: a deterministic scope-alignment verdict, saved beside the judge's.

It never decides the result; it is a fixed, inspectable baseline to compare the
LLM against.  Fixed in advance:

COVERAGE   REQ items with at least one in-scope edit at a location serving
           them (directly or as a listed alternative).  OUT items are not
           counted: they restate a requirement's outcome and are often mapped
           to where the outcome shows, not where it is produced.

EXTRA SCOPE (only definite/possible evidence)
    1.0  edit outside the issue scope with no link to it  (outside_unlinked)
    1.0  new code used by nothing in scope                (new_code_unlinked)
    0.5  an edit that introduces new attributes           (state the issue never had)
    0.5  an edit that removes an existing condition and   (behaviour widened)
         now changes behaviour unconditionally
    0.5  an always-on change at a location that is only   (protected behaviour
         protected (not implementing)                      changed beyond the trigger)
    0.5  an edit whose new super(Ancestor, self) call   (behaviour the base code
         skips parent implementations                    had no longer runs)
    0.5  an always-on change at a location Stage 1 marked (change not limited to
         "may change only for the trigger"; or an           the trigger)
         existing-condition change there when the trigger
         is not clear
    Edits outside the scope but linked to the issue are never extra scope.
    New conditions that might not match a trigger are left to the judge.

VERDICT (three verdicts, as in the intent analyser)
    both_aligned  both patches edit exactly the same locations with equal extra
                  scope (they differ in HOW, not WHERE -- same scope)
    otherwise     more requirements covered wins (clear); else extra-scope
                  difference >= 1.0 -> the smaller wins (clear); a smaller
                  non-zero difference -> the smaller wins (slight); equal ->
                  both_aligned (any lean decides, as in the judge)
    Notes, never a separate verdict: no patch edits a listed location (the
    issue scope is a weak reference); a call graph is missing.
"""

from __future__ import annotations

from .summary import IMPLEMENTING, IN_SCOPE

CLEAR_EXTRA_DIFFERENCE = 1.0


def extra_scope(summary: dict) -> list[dict]:
    items = []
    new_attribute_edits = {e for s in summary["state"]
                           if s.get("exists_in_base") is False
                           and s["owner_confidence"] in {"definite", "possible"}
                           for e in s["written_by"]}
    for edit in summary["edits"]:
        if edit["kind"] != "definition" or edit["change_condition"] in {"non_behavioural", None}:
            continue
        cond = edit["change_condition"]
        if edit["placement"] == "outside_unlinked":
            items.append(_item(edit, 1.0, "edit outside the issue scope with no link to it"))
        if edit["placement"] == "new_code_unlinked":
            items.append(_item(edit, 1.0, "new code not used by anything in scope"))
        if edit["id"] in new_attribute_edits:
            items.append(_item(edit, 0.5, "introduces attributes the base code never had"))
        if edit["removed_conditions"] and cond == "unconditional":
            items.append(_item(edit, 0.5, "removes an existing condition; behaviour widened"))
        roles = set(edit.get("roles", []))
        if edit["placement"] in IN_SCOPE and roles and not roles & IMPLEMENTING \
                and "protected" in roles and cond == "unconditional":
            items.append(_item(edit, 0.5, "always-on change to protected behaviour"))
        if edit.get("skips"):
            skipped = ", ".join(".".join(q.split(".")[-2:]) for q in edit["skips"])
            items.append(_item(edit, 0.5, f"skips parent implementation(s) {skipped}; "
                                          "behaviour the base code had no longer runs"))
        conditional = edit.get("conditional")
        if conditional and (cond == "unconditional" or (
                cond == "existing_condition" and not conditional.get("trigger_clear"))):
            items.append(_item(edit, 0.5, "change at a may-change-only-for-the-trigger location "
                                          "is not limited to a new condition"))
    return items


def coverage(issue: dict, summary: dict) -> dict:
    """Over REQ items only.  OUT items restate what a requirement achieves and
    are often mapped to other locations (where the outcome becomes visible), so
    counting them by location would penalise a focused fix that produces the
    outcome from one place.  The judge still sees every item."""
    reached = summary["requirements_reached"]
    reqs = [r for r in issue["requirements"] if r["id"].startswith("REQ-")] or issue["requirements"]
    return {req["id"]: bool(reached.get(req["id"])) for req in reqs}


def rule_verdict(issue: dict, gold: dict, candidate: dict) -> dict:
    sides = {"gold": gold, "candidate": candidate}
    cov = {arm: coverage(issue, s) for arm, s in sides.items()}
    extra = {arm: extra_scope(s) for arm, s in sides.items()}
    score = {arm: round(sum(i["weight"] for i in extra[arm]), 2) for arm in sides}
    covered = {arm: sum(cov[arm].values()) for arm in sides}
    in_scope = {arm: any(e["placement"] in IN_SCOPE for e in s["edits"]) for arm, s in sides.items()}
    details = {"coverage": cov, "covered": covered, "extra_scope": extra, "extra_score": score,
               "has_in_scope_edit": in_scope, "no_reference": not any(in_scope.values())}

    def result(verdict, margin, reason):
        if details.get("notes"):
            reason += " [" + "; ".join(details["notes"]) + "]"
        return {"verdict": verdict, "margin": margin, "reason": reason, **details}

    notes = []
    if not any(in_scope.values()):
        notes.append("no patch edits a listed location (weak reference)")
    missing = [arm for arm, s in sides.items() if s.get("call_graph") != "available"]
    if missing:
        notes.append(f"call graph unavailable for {', '.join(missing)}")
    details["notes"] = notes
    locations = {arm: {e["site"] for e in s["edits"] if e["kind"] == "definition"
                       and e["change_condition"] != "non_behavioural"}
                 for arm, s in sides.items()}
    if locations["gold"] == locations["candidate"] and score["gold"] == score["candidate"]:
        return result("both_aligned", None,
                      "both patches change the same locations with equal extra scope; they "
                      "differ in how, not where (same scope)")
    if covered["gold"] != covered["candidate"]:
        winner = max(sides, key=lambda a: covered[a])
        return result(f"{winner}_more_aligned", "clear",
                      f"{winner} covers more requirements ({covered[winner]} vs "
                      f"{covered['gold' if winner == 'candidate' else 'candidate']})")
    diff = score["gold"] - score["candidate"]
    if abs(diff) >= CLEAR_EXTRA_DIFFERENCE:
        winner = "candidate" if diff > 0 else "gold"
        return result(f"{winner}_more_aligned", "clear",
                      f"equal coverage; {winner} has less extra scope "
                      f"({score[winner]} vs {score['gold' if winner == 'candidate' else 'candidate']})")
    if diff == 0:
        return result("both_aligned", None, "equal coverage and equal extra scope")
    winner = "candidate" if diff > 0 else "gold"
    return result(f"{winner}_more_aligned", "slight",
                  f"equal coverage; {winner} has slightly less extra scope "
                  f"({score[winner]} vs {score['gold' if winner == 'candidate' else 'candidate']})")


def _item(edit: dict, weight: float, why: str) -> dict:
    return {"edit": edit["id"], "qname": edit["qname"], "weight": weight, "why": why}
