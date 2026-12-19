"""Plain-text view of a Stage 2 patch profile, in the style of the other logs."""

from __future__ import annotations

SIGN = {"modified": "~", "added": "+", "removed": "-", "documentation_only": "d",
        "formatting_only": "f"}


def _short(qname: str | None, keep: int = 2) -> str:
    if not qname:
        return "?"
    return ".".join(qname.split(".")[-keep:])


def _label(qname: str | None, role: str | None) -> str:
    name = _short(qname)
    if role and role.startswith("property_"):
        return f"{name} ({role.split('_', 1)[1]})"
    return name


def _effect(e: dict) -> str:
    kind = e["kind"]
    if kind in {"attribute_write", "attribute_mutate", "attribute_delete"}:
        owner = e.get("owner")
        slot = f"{_short(owner, 1)}.{e['attribute']}" if owner else e.get("target")
        verb = {"attribute_write": "writes", "attribute_mutate": "mutates",
                "attribute_delete": "deletes"}[kind]
        tail = f" = {e['value']}" if e.get("value") and kind == "attribute_write" else ""
        return f"{verb} {slot}{tail}"
    if kind == "call":
        return f"calls {e['callee']}({e.get('arguments') or ''})"
    if kind in {"return", "yield"}:
        return f"{kind}s {e.get('value_shape')}: {e.get('value') or ''}".rstrip(": ")
    if kind == "raise":
        return f"raises {e['exception']}"
    if kind == "catch":
        return f"catches {e['exception']}"
    if kind == "local_assign":
        return f"sets {e['target']} = {e.get('value') or ''}"
    return f"{kind} {e.get('target') or e.get('value') or ''}".rstrip()


def _guards(e: dict) -> str:
    if not e["guards"]:
        return "always"
    g = e["guards"][-1]
    sense = {"when_true": "if", "when_false": "unless", "loop_body": "in loop",
             "on_exception": "on", "case": "case", "test": "testing"}.get(g["sense"], g["sense"])
    return f"{sense} {g['condition']}"[:60]


def render_profile(profile: dict, arm: str, firewall: dict | None = None, top: int = 12) -> str:
    fp = profile["edit_footprint"]
    c = profile["summary_counts"]
    out = [f"== {profile['instance_id']}   stage 2 patch profile   ({arm})"]
    if firewall is not None:
        out.append(f"   firewall    ok   {len(firewall['files_accessed'])} project files read, "
                   f"{len(firewall['subprocesses'])} subprocesses")
    out.append(f"   footprint   files {c['files_changed']} ({c['production_files']} production)   "
               f"sites {c['edit_sites']} ({c['definition_sites']} definition, "
               f"{c['file_scope_sites']} file-level)   added {c['added_definitions']}, "
               f"removed {c['removed_definitions']}")
    conditions = {r["site"]: r for r in profile["change_conditions"]}
    effects = {e["site"]: e for e in profile["behavioral_effects"]}
    first = True
    for site in fp["sites"]:
        record = conditions.get(site["id"], {})
        eff = effects.get(site["id"], {"added": [], "removed": []})
        name = _label(site["qname"], site["definition_role"]) if site["kind"] == "definition" \
            else f"{site['file']} (file level)"
        extra = ""
        if eff["added"] or eff["removed"]:
            extra = f"   effects +{len(eff['added'])} -{len(eff['removed'])}"
        if record.get("new_conditions") or record.get("removed_conditions"):
            extra += (f"   conditions +{len(record.get('new_conditions', []))} "
                      f"-{len(record.get('removed_conditions', []))}")
        out.append(f"   {'edited' if first else '':<11} {SIGN.get(site['change'], '?')} "
                   f"{name:<46} {record.get('change_condition', '?'):<18}{extra}")
        first = False
        shown = [("+", e) for e in eff["added"]] + [("-", e) for e in eff["removed"]]
        for sign, e in shown[:6]:
            out.append(f"   {'':<11}     {sign} {_effect(e)[:70]:<70}  [{_guards(e)}]")
        if len(shown) > 6:
            out.append(f"   {'':<11}     ... {len(shown) - 6} more effects")
        refs = site.get("referenced_from")
        if refs and refs.get("hits"):
            names = ", ".join(f"{_short(h['qname'])} ({h['usage']})" for h in refs["hits"][:4])
            out.append(f"   {'':<11}     used by: {names}")
    for index, change in enumerate(profile["contract_changes"][:top]):
        detail = " ".join(str(change[k]) for k in ("parameter", "attribute", "key") if change.get(k))
        arrow = ""
        if change.get("before") is not None or change.get("after") is not None:
            arrow = f"{change.get('before', '')!s} -> {change.get('after', '')!s}"
        out.append(f"   {'contracts' if index == 0 else '':<11} {change['kind']:<30} "
                   f"{_short(change.get('symbol')):<30} {detail} {arrow}".rstrip()[:160])
    if len(profile["contract_changes"]) > top:
        out.append(f"   {'':<11} ... {len(profile['contract_changes']) - top} more")
    for index, slot in enumerate(profile["state_changes"]):
        users = slot.get("users", {})
        by = users.get("definitions_by_confidence", {})
        changes = ", ".join(sorted({f"{ch['change']}{' guarded' if ch['guarded'] else ''} in "
                                    f"{_short(ch['symbol'], 1)}"
                                    + (" (owner possible)" if ch.get("owner_confidence") == "possible"
                                       else "")
                                    + (" (already written here)" if ch.get("previously_written_here")
                                       else "")
                                    for ch in slot["changes"]}))
        existing = slot.get("exists_in_base")
        tag = "" if existing is None else ("  [exists in base]" if existing else "  [new attribute]")
        out.append(f"   {'state' if index == 0 else '':<11} {slot['slot']:<32} "
                   f"owner {slot['owner_confidence']:<8} {changes[:60]}{tag}")
        if users.get("status") == "searched":
            out.append(f"   {'':<11}   other users: {by.get('definite', 0)} definite, "
                       f"{by.get('possible', 0)} possible, {by.get('weak', 0)} weak")
            for hit in [h for h in users["hits"] if h["confidence"] != "weak"][:4]:
                out.append(f"   {'':<11}     {hit['confidence']:<9} {_short(hit['qname']):<40} "
                           f"{','.join(hit['modes'])}")
    for index, surface in enumerate(profile["exposure_surface"].get("attribute_users", [])):
        by = surface["users"].get("definitions_by_confidence", {})
        modes = "/".join(surface["users"].get("modes_counted", []))
        out.append(f"   {'attr users' if index == 0 else '':<11} {surface['slot']:<32} "
                   f"({'; '.join(surface['reasons'])}; counting {modes})   "
                   f"{by.get('definite', 0)} definite, "
                   f"{by.get('possible', 0)} possible, {by.get('weak', 0)} weak")
        for hit in [h for h in surface["users"].get("hits", []) if h["confidence"] != "weak"][:3]:
            out.append(f"   {'':<11}     {hit['confidence']:<9} {_short(hit['qname']):<40} "
                       f"{','.join(hit['modes'])}")
    deps = profile["dependency_changes"]
    for index, item in enumerate(deps["imports"]):
        sign = "+" if item["kind"] == "import_added" else "-"
        out.append(f"   {'imports' if index == 0 else '':<11} {sign} "
                   f"{item.get('after') or item.get('before')}   ({item['file']})")
    x = profile["exposure_surface"]["breadth"]
    out.append(f"   exposure    callers {x['direct_callers']}, upstream<=3 {x['upstream_within_3']}, "
               f"callees {x['callees']}, public production callers "
               f"{x['public_production_callers']}, overrides {x['overrides']}, "
               f"overridden by {x['overridden_by']}   (call graph: {x['call_graph']})")
    for site in profile["exposure_surface"]["per_site"]:
        for o in site["overrides"][:3]:
            out.append(f"   {'':<11}   {_short(site['symbol'])} {o['relationship']} "
                       f"{_short(o['qname'])} ({o['confidence']})")
    for index, surface in enumerate(profile["exposure_surface"]["public_surfaces"][:top]):
        out.append(f"   {'public' if index == 0 else '':<11} {_short(surface['symbol']):<40} "
                   f"{surface['reason']}")
    for index, art in enumerate(profile["changed_artifacts"]):
        out.append(f"   {'artifacts' if index == 0 else '':<11} {art.get('change', ''):<9} "
                   f"{art['path']:<50} {art.get('role')} {art.get('verification_status') or ''}")
    for index, claim in enumerate(profile["claims"][:6]):
        out.append(f"   {'claims' if index == 0 else '':<11} [{claim['status']}] "
                   f"{_short(claim['symbol'], 1)}: \"{(claim['text'] or '')[:90]}\"")
    if len(profile["claims"]) > 6:
        out.append(f"   {'':<11} ... {len(profile['claims']) - 6} more")
    for index, gap in enumerate(profile["coverage"]["gaps"]):
        where = gap.get("edit") or _short(gap.get("symbol")) or gap.get("site", "") or ""
        out.append(f"   {'gaps' if index == 0 else '':<11} {gap['kind']:<34} "
                   f"{str(where)[:40]:<40} ({gap['source']}"
                   + (", traced by stage 2)" if gap.get("addressed_by") else ")"))
    out.append(f"   summary     {c['change_conditions']}   effects +{c['effects_added']} "
               f"-{c['effects_removed']}   contracts {c['contract_changes']} "
               f"({c['public_contract_changes']} public)   slots {c['changed_slots']}")
    return "\n".join(out)
