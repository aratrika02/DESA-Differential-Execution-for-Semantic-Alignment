"""Stage 3B: the text the judge reads -- the issue scope and two anonymous
patch scopes (A, B).

Nothing here may reveal which patch is the reference: no arm names, no
comments the patch wrote (claims), no added scripts or tests (artifacts) --
agents and humans write those differently.  Every line carries an ID the
judge must cite: REQ-/OUT-/TRIG-/PRES-/FAIL-/AMB-, L<n> for locations, and
<A|B>.E<n> / .S<n> / .C<n> / .G<n> for a patch's edits, state, contracts, gaps.
"""

from __future__ import annotations

from .summary import IN_SCOPE

SHOW_EFFECTS = 4


def _short(qname: str | None, keep: int = 3) -> str:
    if not qname:
        return "?"
    return ".".join(qname.split(".")[-keep:])


def _named(qname: str | None, role: str | None) -> str:
    name = _short(qname)
    if role and role.startswith("property_"):
        return f"{name} ({role.split('_', 1)[1]})"
    return name


def scored_ids(issue: dict) -> set[str]:
    reqs = {r["id"] for r in issue["requirements"] if r["id"].startswith("REQ-")}
    return reqs or {r["id"] for r in issue["requirements"]}


def issue_ids(issue: dict) -> set[str]:
    ids = {i["id"] for key in ("requirements", "triggers", "preservation", "failures")
           for i in issue[key]}
    ids |= {a["id"] for a in issue["ambiguities"]}
    ids |= {l["id"] for l in issue["locations"]}
    return ids


def patch_ids(summary: dict, prefix: str) -> set[str]:
    return {f"{prefix}.{x['id']}" for key in ("edits", "state", "contracts", "gaps")
            for x in summary[key]}


def render_issue(issue: dict) -> str:
    out = ["ISSUE SCOPE", f"  summary: {issue['summary']}"]
    scored = scored_ids(issue)
    groups = (
        ("requirements (what the fix must do; coverage is scored on these)",
         [i for i in issue["requirements"] if i["id"] in scored]),
        ("expected outcomes (what the requirements achieve; context, not scored)",
         [i for i in issue["requirements"] if i["id"] not in scored]),
        ("triggers (when the problem occurs)", issue["triggers"]),
        ("must stay the same", issue["preservation"]),
        ("observed failures", issue["failures"]),
    )
    for label, entries in groups:
        if entries:
            out.append(f"  {label}:")
            for item in entries:
                tag = "" if item["explicitness"] == "explicit" else " [inferred]"
                out.append(f"    {item['id']}: {item['statement']}{tag}")
    out.append("  locations in the code before the fix (where the behaviour lives):")
    for loc in issue["locations"]:
        roles = "; ".join(f"{role} for {','.join(v['items']) or '-'}"
                          for role, v in sorted(loc["roles"].items()))
        out.append(f"    {loc['id']}  {_named(loc['qname'], loc.get('definition_role'))}  "
                   f"[{roles}]")
        cond = loc.get("conditional")
        if cond:
            when = ", ".join(cond["trigger_items"]) if cond["trigger_clear"] else "unclear trigger"
            out.append(f"         may change only for {when}; must keep "
                       f"{', '.join(cond['must_preserve'])} otherwise")
    if issue["alternatives"]:
        out.append("  alternatives (a fix at ANY one option covers the item):")
        for alt in issue["alternatives"]:
            options = " | ".join(f"{o['label']}: {','.join(o['locations'])}" for o in alt["options"])
            out.append(f"    {alt['item_id']}: {options}")
    if issue["ambiguities"]:
        out.append("  open questions in the issue:")
        out += [f"    {a['id']}: {a['question']}" for a in issue["ambiguities"]]
    if issue["unresolved"]:
        out.append(f"  items with no mapped location: {', '.join(issue['unresolved'])}")
    return "\n".join(out)


def changed_definitions(summary: dict) -> set[str]:
    """Definitions whose behaviour the patch changes (as in the rule baseline)."""
    return {e["site"] for e in summary["edits"] if e["kind"] == "definition"
            and e["change_condition"] != "non_behavioural"}


def render_locations_changed(a: dict, b: dict) -> str:
    sa, sb = changed_definitions(a), changed_definitions(b)
    return (f"LOCATIONS CHANGED: A changes {len(sa)} definition(s), B changes {len(sb)}; "
            f"the same set: {'yes' if sa == sb else 'no'}")


PLACEMENT_TEXT = {
    "in_scope": "in issue scope at {loc}",
    "in_scope_nested": "inside in-scope {loc}",
    "new_code_supporting": "new code, used by in-scope/connected code",
    "new_code_unlinked": "new code, not used by anything in scope",
    "connected": "outside the listed locations, connected to them",
    "outside_but_issue_linked": "outside the listed locations, weakly linked to the issue "
                                "(the issue scope may have missed it)",
    "outside_unlinked": "outside the issue scope, no link found",
    "file_level": "file-level statement",
}


def _effect(e: dict) -> str:
    kind = e["kind"]
    if kind.startswith("attribute_"):
        owner = e.get("owner")
        slot = f"{_short(owner, 1)}.{e['attribute']}" if owner else e.get("target")
        verb = {"attribute_write": "writes", "attribute_mutate": "mutates",
                "attribute_delete": "deletes"}[kind]
        text = f"{verb} {slot}" + (f" = {e['value']}" if e.get("value") else "")
    elif kind == "call":
        text = f"calls {e['callee']}({e.get('arguments', '')})"
    elif kind in {"return", "yield"}:
        text = f"{kind}s {e.get('value', '')}"
    elif kind in {"raise", "catch"}:
        text = f"{kind}s {e.get('exception')}"
    elif kind == "local_assign":
        text = f"sets {e.get('target')} = {e.get('value', '')}"
    else:
        text = f"{kind} {e.get('target') or e.get('value') or ''}"
    if e.get("condition"):
        sense = {"when_true": "if", "when_false": "unless", "test": "testing",
                 "loop_body": "in loop over", "on_exception": "on"}.get(e.get("sense"), e.get("sense"))
        text += f"   [{sense} {e['condition']}]"
    else:
        text += "   [always]"
    return text[:200]


def render_patch(summary: dict, prefix: str) -> str:
    out = [f"PATCH {prefix} SCOPE"]
    for edit in summary["edits"]:
        place = PLACEMENT_TEXT[edit["placement"]].format(loc=edit.get("location"))
        name = (_named(edit["qname"], edit["definition_role"]) if edit["kind"] == "definition"
                else f"{edit['file']} (file level: {', '.join(edit.get('statement_kinds') or [])})")
        out.append(f"  {prefix}.{edit['id']}  {edit['change']} {name}")
        out.append(f"        placement: {place}")
        for link in ([] if edit["placement"] in IN_SCOPE else edit["links"][:3]):
            target = link.get("location") or link.get("edit") or ""
            target = f"{prefix}.{target}" if target.startswith("E") else target
            out.append(f"        link: {link['type']} {target} ({link['confidence']}) "
                       f"{link['detail'][:100]}")
        if edit.get("skips"):
            out.append(f"        skips parent implementation(s): "
                       f"{', '.join(_short(q, 2) for q in edit['skips'])} -- what they did "
                       f"for this class no longer runs (behaviour the code before the fix had)")
        if edit.get("uses_issue_names") and edit["placement"] not in IN_SCOPE:
            out.append(f"        uses issue names: {', '.join(edit['uses_issue_names'])}")
        if edit["change_condition"]:
            conds = ""
            if edit["new_conditions"]:
                conds += f"; new conditions: {' | '.join(edit['new_conditions'])}"
            if edit["removed_conditions"]:
                conds += f"; removed conditions: {' | '.join(edit['removed_conditions'])}"
            out.append(f"        change applies: {edit['change_condition']}{conds}")
        shown = [("+", e) for e in edit["effects_added"]] + [("-", e) for e in edit["effects_removed"]]
        for sign, e in shown[:SHOW_EFFECTS]:
            out.append(f"        {sign} {_effect(e)}")
        total = edit["effects_total"]["added"] + edit["effects_total"]["removed"]
        if total > min(len(shown), SHOW_EFFECTS):
            out.append(f"        ... {total - min(len(shown), SHOW_EFFECTS)} more effects")
        if edit.get("reach"):
            r = edit["reach"]
            out.append(f"        reach: callers {r['callers']}, upstream {r['upstream']}, "
                       f"overrides {r['overrides']}" + ("; public" if edit["public"] else ""))
    for s in summary["state"]:
        new = {True: "existing attribute", False: "NEW attribute",
               None: "owner unknown; not shown to be new"}[s.get("exists_in_base")]
        if s.get("owner_by_name"):
            new += (" (unchanged code already sets self." + s["slot"].rsplit(".", 1)[-1]
                    + " in " + ", ".join(_short(c, 1) for c in s["owner_by_name"]) + ")")
        users = f"used elsewhere by {s['users']['definite']} definite, {s['users']['possible']} possible"
        scope_users = f"; used by in-scope {','.join(s['in_scope_users'])}" if s["in_scope_users"] else ""
        out.append(f"  {prefix}.{s['id']}  {s['slot']}  ({new}, owner {s['owner_confidence']}); "
                   f"written by {','.join(f'{prefix}.{e}' for e in s['written_by'])}"
                   f"{' under conditions' if s['guarded'] else ''}; {users}{scope_users}")
    for c in summary["contracts"]:
        arrow = f"{c['before']} -> {c['after']}" if c["before"] or c["after"] else ""
        out.append(f"  {prefix}.{c['id']}  {c['kind']} {_short(c['symbol'])} {c['detail']} {arrow}"
                   f"{' (public)' if c['public'] else ''}".rstrip())
    for g in summary["gaps"]:
        out.append(f"  {prefix}.{g['id']}  could not determine: {g['kind']} ({_short(str(g['where']))})")
    reached = summary.get("requirements_reached", {})
    scored = summary.get("_scored") or [k for k in reached if k.startswith("REQ-")] or list(reached)
    parts = [f"{req}: {', '.join(f'{prefix}.{e}' for e in edits)}" for req, edits in reached.items()
             if edits and req in scored]
    out.append("  reaches by location: " + ("; ".join(parts) if parts else "no listed location"))
    b = summary["breadth"]
    out.append(f"  overall reach: direct callers {b['direct_callers']}, upstream {b['upstream_within_3']}, "
               f"public definitions touched {b['public_definitions_touched']}")
    return "\n".join(out)
