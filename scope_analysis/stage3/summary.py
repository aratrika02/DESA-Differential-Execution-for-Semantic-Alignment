"""Stage 3A: what a patch changed, placed against the issue's scope.

Two parts, both deterministic:

ISSUE SCOPE (from Stage 1 only; identical for both patches)
    requirements, triggers, preservation items, failures, ambiguities, and
    LOCATIONS L1..Ln -- every base-code definition Stage 1 mapped, with its
    roles, the items it serves, conditional-change notes and alternatives.

PATCH SCOPE (from this patch's Stage 2 profile)
    every behavioural edit E1..En with a PLACEMENT:

    in_scope                the edited definition is a location
    in_scope_nested         it is defined inside an in-scope function
    new_code_supporting     added by the patch, used by in-scope or connected code
    new_code_unlinked       added by the patch, used by nothing in scope
    connected               not a location, but linked to one by definite or
                            possible evidence: a call (from the call graph, or
                            `.name(` text when only one definition has that
                            name), shared state, the class hierarchy (incl. a
                            method a listed class inherits), membership of an
                            in-scope class, or containing an in-scope nested
                            definition
    outside_but_issue_linked  linked only by weak evidence, or retrieved for
                            the issue without being mapped (Stage 1 likely
                            missed it)
    outside_unlinked        none of the above
    file_level              an edit outside any definition (imports, constants)

    plus changed state S1.., contract changes C1.., unresolved gaps G1..,
    and which requirements the edits reach.  `skips` lists parent methods an
    edit's new `super(Ancestor, self)` call jumps over (Stage 2).

    Each edit also lists `uses_issue_names`: names the issue is about (strong
    identifiers from the issue that the requirement/trigger statements also
    use, e.g. an option name) found in the edit's own changed code.  An edit
    that calls new code gets a `calls_new_code` link to it.  Both are evidence
    for the judge, not placements.
"""

from __future__ import annotations

import re

ROLE_SECTIONS = (
    ("likely_implementation_locations", "likely_implementation"),
    ("allowed_supporting_scope", "allowed_supporting"),
    ("required_surfaces", "entry_point"),
    ("protected_scope", "protected"),
    ("symptom_sites", "symptom_site"),
)
ROLE_RANK = {role: i for i, (_, role) in enumerate(ROLE_SECTIONS)}
IMPLEMENTING = {"likely_implementation", "allowed_supporting"}
EFFECT_PRIORITY = {"attribute_write": 0, "attribute_mutate": 0, "attribute_delete": 0,
                   "raise": 1, "return": 2, "yield": 2, "catch": 3, "call": 4,
                   "local_assign": 5, "assert": 6, "item_assign": 6}
MAX_EFFECTS = 6
IN_SCOPE = {"in_scope", "in_scope_nested"}
CALL_LINKS = {"calls", "called_by", "called_by_name"}
# Too common to tie an edit to the issue by name alone.
GENERIC_NAMES = {"self", "cls", "__init__", "__call__", "__str__", "__repr__", "__get__",
                 "__set__", "get", "set", "run", "call", "value", "values", "name", "data",
                 "objects", "create", "all", "filter", "update", "save", "copy", "items"}


# --------------------------------------------------------------------------
# issue scope
# --------------------------------------------------------------------------

def issue_scope(expected: dict, spec: dict, retrieval: dict) -> dict:
    def items(entries):
        return [{"id": e["id"], "statement": e["statement"],
                 "explicitness": e.get("explicitness", "explicit")} for e in entries]

    by_sid: dict[str, dict] = {}
    for section, role in ROLE_SECTIONS:
        for entry in expected.get(section, []):
            loc = by_sid.setdefault(entry["stable_id"], {
                "stable_id": entry["stable_id"], "qname": entry["qname"],
                "definition_role": entry.get("definition_role"), "roles": {},
                "file": entry.get("file")})
            loc["roles"][role] = {"items": entry.get("item_ids", []),
                                  "confidence": entry.get("confidence")}
    for alt in expected.get("alternative_implementation_locations", []):
        for option in alt["options"]:
            for sid in option["stable_ids"]:
                if sid not in by_sid:
                    qname = sid.split("|")[2] if sid.count("|") >= 2 else sid
                    role = sid.split("|")[4] if sid.count("|") >= 4 else None
                    by_sid[sid] = {"stable_id": sid, "qname": qname, "definition_role": role,
                                   "roles": {"alternative_only": {"items": [alt["item_id"]],
                                                                  "confidence": "possible"}},
                                   "file": None}
    ordered = sorted(by_sid.values(), key=lambda l: (
        min(ROLE_RANK.get(r, 9) for r in l["roles"]), l["qname"], l["stable_id"]))
    for index, loc in enumerate(ordered, 1):
        loc["id"] = f"L{index}"
    lid = {loc["stable_id"]: loc["id"] for loc in ordered}
    conditional = {c["stable_id"]: {k: c[k] for k in ("change_allowed_for", "trigger_items",
                                                      "must_preserve", "trigger_clear")}
                   for c in expected.get("conditional_changes", [])}
    for loc in ordered:
        if loc["stable_id"] in conditional:
            loc["conditional"] = conditional[loc["stable_id"]]
    alternatives = [{"item_id": alt["item_id"],
                     "options": [{"label": o["label"],
                                  "locations": sorted({lid[s] for s in o["stable_ids"]},
                                                      key=lambda x: int(x[1:]))}
                                 for o in alt["options"]]}
                    for alt in expected.get("alternative_implementation_locations", [])]
    mapped = set(by_sid)
    retrieved = sorted({c["stable_id"] for c in retrieval.get("candidates", [])} - mapped)
    names = set()
    for ident in retrieval.get("identifiers", []):
        if "path" in ident.get("kinds", []):
            continue
        for part in ident["text"].split("."):
            if len(part) >= 3 and part not in GENERIC_NAMES:
                names.add(part)
    statements = [e["statement"] for key in ("required_behaviors", "trigger_conditions")
                  for e in expected.get(key, [])]
    return {
        "summary": expected.get("summary", ""),
        "requirements": items(expected.get("required_behaviors", [])),
        "triggers": items(expected.get("trigger_conditions", [])),
        "preservation": items(expected.get("preservation_requirements", [])),
        "failures": items(expected.get("observed_failures", [])),
        "ambiguities": [{"id": a["id"], "question": a["question"]}
                        for a in expected.get("ambiguities", [])],
        "unresolved": [u["item_id"] for u in expected.get("unresolved_requirements", [])],
        "locations": ordered,
        "alternatives": alternatives,
        "retrieved_not_mapped": retrieved,
        "issue_names": sorted(names),
        "feature_names": feature_names(retrieval.get("identifiers", []), statements),
    }


FEATURE_KINDS_EXCLUDED = {"path", "capitalized", "keyword_argument"}


def _name_pattern(name: str) -> re.Pattern:
    """`private-members` also matches `private_members` (option -> attribute)."""
    body = "".join("[-_]" if ch in "-_" else re.escape(ch) for ch in name)
    return re.compile(r"(?<![\w-])" + body + r"(?![\w-])")


def _compound(name: str) -> bool:
    """`private-members`, `values_list`, `SimpleLazyObject` -- not a plain word
    like `query` or `models`, which ordinary code mentions everywhere."""
    core = name.strip("_")
    return bool(re.search(r"[-_]", core) or re.search(r"[a-z][A-Z]", core))


def feature_names(identifiers: list[dict], statements: list[str]) -> list[str]:
    """Names the issue is ABOUT: a strong, compound identifier from the issue
    text (not only in the reporter's example code, not a path, not a plain
    word) that the requirement or trigger statements also use.  Used to mark
    edits whose own code handles one of these names."""
    out = set()
    for ident in identifiers:
        name = ident.get("name") or ""
        kinds = set(ident.get("kinds", []))
        if (ident.get("strength") != "strong" or ident.get("example_definition_only")
                or kinds & FEATURE_KINDS_EXCLUDED or len(name) < 3
                or name in GENERIC_NAMES or name.startswith("__") or not _compound(name)):
            continue
        pattern = _name_pattern(name)
        if any(pattern.search(s) for s in statements):
            out.add(name)
    return sorted(out)


def names_used(texts: list[str | None], names: list[str]) -> list[str]:
    return sorted(n for n in names if any(_name_pattern(n).search(t or "") for t in texts))


# --------------------------------------------------------------------------
# patch scope
# --------------------------------------------------------------------------

def _attr_mentioned(attribute: str, texts: list[str]) -> bool:
    pattern = re.compile(r"\." + re.escape(attribute) + r"\b")
    return any(pattern.search(t or "") for t in texts)


def patch_scope(issue: dict, profile: dict) -> dict:
    locations = issue["locations"]
    loc_by_sid = {l["stable_id"]: l for l in locations}
    loc_by_qname: dict[str, list[dict]] = {}
    for loc in locations:
        loc_by_qname.setdefault(loc["qname"], []).append(loc)
    function_locs = [l for l in locations if l.get("definition_role") not in {"class", None}]
    class_locs = {l["qname"]: l for l in locations if l.get("definition_role") == "class"}
    retrieved = set(issue["retrieved_not_mapped"])
    issue_names = set(issue.get("issue_names", []))
    features = issue.get("feature_names", [])

    footprint = profile["edit_footprint"]
    conditions = {r["site"]: r for r in profile["change_conditions"]}
    effects = {e["site"]: e for e in profile["behavioral_effects"]}
    exposure = {s["site"]: s for s in profile["exposure_surface"]["per_site"]}
    skips: dict[str, list[str]] = {}
    for s in profile.get("skipped_implementations", []):
        skips.setdefault(s["site"], []).extend(m["qname"] for m in s["skipped"])
    sites = [s for s in footprint["sites"]
             if s["kind"] == "definition" or s.get("file_role") == "production_source"]

    edits: list[dict] = []
    for index, site in enumerate(sorted(sites, key=lambda s: (s["file"] or "", s["id"])), 1):
        record = conditions.get(site["id"], {})
        eff = effects.get(site["id"], {"added": [], "removed": []})
        code_texts = [t for e in eff["added"] + eff["removed"]
                      for t in (e.get("value"), e.get("target"), e.get("callee"),
                                e.get("arguments"), e.get("attribute"),
                                *(g.get("condition") for g in e.get("guards") or []))]
        code_texts += record.get("new_conditions", []) + record.get("removed_conditions", [])
        edits.append({
            "id": f"E{index}", "site": site["id"], "qname": site["qname"],
            "file": site["file"], "kind": site["kind"],
            "definition_role": site.get("definition_role"), "change": site["change"],
            "public": site.get("public", False),
            "change_condition": record.get("change_condition"),
            "new_conditions": record.get("new_conditions", []),
            "removed_conditions": record.get("removed_conditions", []),
            "effects_added": _key_effects(eff["added"]),
            "effects_removed": _key_effects(eff["removed"]),
            "effects_total": {"added": len(eff["added"]), "removed": len(eff["removed"])},
            "statement_kinds": site.get("statement_kinds"),
            "skips": sorted(set(skips.get(site["id"], []))),
            "uses_issue_names": (names_used(code_texts, features)
                                 if site["kind"] == "definition" else []),
            "_referenced_from": site.get("referenced_from"),
        })
    by_site = {e["site"]: e for e in edits}

    # slots this patch changed, and the edits that wrote them
    slots = profile.get("state_changes", [])
    writes_by_site: dict[str, list[dict]] = {}
    for slot in slots:
        for change in slot["changes"]:
            writes_by_site.setdefault(change["site"], []).append(slot)

    # first pass: in scope, nested, issue-retrieved
    for edit in edits:
        edit["links"] = []
        if edit["kind"] != "definition":
            edit["placement"] = "file_level"
            continue
        loc = loc_by_sid.get(edit["site"])
        if loc:
            edit["placement"], edit["location"] = "in_scope", loc["id"]
            continue
        parent = next((l for l in sorted(function_locs, key=lambda l: -len(l["qname"]))
                       if edit["qname"].startswith(l["qname"] + ".")), None)
        if parent is not None:
            edit["placement"], edit["location"] = "in_scope_nested", parent["id"]
            continue
        edit["placement"] = None

    in_scope_texts = []
    for edit in edits:
        if edit["placement"] in IN_SCOPE:
            for e in edit["effects_added"] + edit["effects_removed"]:
                in_scope_texts += [e.get("value"), e.get("target"), e.get("callee"),
                                   e.get("arguments"), e.get("condition")]
            in_scope_texts += edit["new_conditions"] + edit["removed_conditions"]

    # second pass: links for every definition edit; placement for the rest
    for edit in edits:
        if edit["kind"] != "definition":
            continue
        links = []
        x = exposure.get(edit["site"], {})
        for relation, field in (("called_by", "callers"), ("calls", "callees")):
            for item in x.get(field, {}).get("items", []):
                for loc in loc_by_qname.get(item["qname"], []):
                    links.append(_link(relation, loc, item.get("confidence", "possible"),
                                       item["qname"]))
        for item in x.get("name_callers", {}).get("items", []):
            for loc in loc_by_qname.get(item["qname"], []):
                links.append(_link("called_by_name", loc, item.get("confidence", "possible"),
                                   item["qname"]))
        for o in x.get("overrides", []) + x.get("inherited_by", []):
            loc = loc_by_sid.get(o["stable_id"])
            if loc:
                links.append(_link(o["relationship"], loc, o["confidence"], o["qname"]))
        container = edit["qname"].rsplit(".", 1)[0] if edit["qname"] else ""
        if container in class_locs and edit["definition_role"] != "class":
            links.append(_link("member_of_in_scope_class", class_locs[container], "possible",
                               container))
        for loc in function_locs:
            if loc["qname"].startswith((edit["qname"] or "") + "."):
                links.append(_link("contains_in_scope_definition", loc, "definite", loc["qname"]))
        for surface in profile["exposure_surface"].get("attribute_users", []):
            if edit["site"] not in surface.get("sites", []):
                continue
            for hit in surface.get("users", {}).get("hits", []):
                loc = loc_by_sid.get(hit.get("stable_id"))
                if loc:
                    links.append(_link("attribute_used_by", loc, hit["confidence"],
                                       f"{surface['slot']} ({','.join(hit['modes'])})"))
        for slot in writes_by_site.get(edit["site"], []):
            for hit in slot.get("users", {}).get("hits", []):
                loc = loc_by_sid.get(hit.get("stable_id"))
                if loc:
                    links.append(_link("shares_state", loc, hit["confidence"],
                                       f"{slot['slot']} ({','.join(hit['modes'])})"))
            if _attr_mentioned(slot["attribute"], in_scope_texts):
                links.append({"type": "state_used_by_in_scope_edit", "location": None,
                              "confidence": "possible",
                              "detail": f"{slot['slot']} is used by an in-scope edit"})
        short = (edit["qname"] or "").rsplit(".", 1)[-1]
        if edit["placement"] is None and short in issue_names:
            links.append({"type": "named_in_issue", "location": None, "confidence": "weak",
                          "detail": f"the issue text mentions {short}"})
        if edit["placement"] is None and edit["site"] in retrieved:
            links.append({"type": "retrieved_for_issue", "location": None, "confidence": "weak",
                          "detail": "Stage 1 retrieved it for the issue but did not map it"})
        edit["links"] = _dedupe(links)
        if edit["placement"] is not None or edit["change"] == "added":
            continue                                   # added code is decided below
        strong = [l for l in edit["links"] if l["confidence"] in {"definite", "possible"}
                  and l["type"] not in {"named_in_issue", "retrieved_for_issue"}]
        weak = [l for l in edit["links"] if l not in strong]
        if strong:
            edit["placement"] = "connected"
        elif weak:
            edit["placement"] = "outside_but_issue_linked"
        else:
            edit["placement"] = "outside_unlinked"

    # added definitions inherit placement from the code that uses them
    for edit in edits:
        if edit["change"] != "added" or edit["placement"] is not None:
            continue
        refs = (edit.get("_referenced_from") or {}).get("hits", [])
        users = []
        for hit in refs:
            if hit.get("confidence") not in {"definite", "possible"}:
                continue
            user = by_site.get(hit.get("stable_id"))
            loc = loc_by_sid.get(hit.get("stable_id"))
            if loc or (user and user["placement"] in IN_SCOPE | {"connected"}):
                users.append(user["id"] if user else loc["id"])
                edit["links"].append({"type": "used_by", "location": loc["id"] if loc else None,
                                      "edit": user["id"] if user else None,
                                      "confidence": hit["confidence"], "detail": hit["qname"]})
        edit["placement"] = "new_code_supporting" if users else (
            "connected" if any(l["confidence"] in {"definite", "possible"}
                               for l in edit["links"]) else "new_code_unlinked")
    # the reverse link: an edit that calls new code the patch added
    by_id = {e["id"]: e for e in edits}
    for edit in edits:
        for link in edit["links"]:
            if link["type"] == "used_by" and link.get("edit") in by_id:
                user = by_id[link["edit"]]
                detail = ".".join((edit["qname"] or "?").split(".")[-2:]) + (f" (uses issue names: {', '.join(edit['uses_issue_names'])})"
                                          if edit["uses_issue_names"] else "")
                user["links"] = _dedupe(user["links"] + [{
                    "type": "calls_new_code", "location": None, "edit": edit["id"],
                    "confidence": link["confidence"], "detail": detail}])
    for edit in edits:
        edit.pop("_referenced_from", None)

    # state, contracts, gaps
    state = []
    for index, slot in enumerate(slots, 1):
        users = slot.get("users", {})
        by = users.get("definitions_by_confidence", {})
        in_scope_users = sorted({loc_by_sid[h["stable_id"]]["id"] for h in users.get("hits", [])
                                 if h.get("stable_id") in loc_by_sid
                                 and h["confidence"] in {"definite", "possible"}},
                                key=lambda x: int(x[1:]))
        state.append({
            "id": f"S{index}", "slot": slot["slot"], "owner": slot.get("owner"),
            "owner_confidence": slot["owner_confidence"],
            "exists_in_base": slot.get("exists_in_base"),
            "owner_by_name": slot.get("owner_by_name"),
            "written_by": sorted({by_site[c["site"]]["id"] for c in slot["changes"]
                                  if c["site"] in by_site}, key=lambda x: int(x[1:])),
            "guarded": all(c["guarded"] for c in slot["changes"]),
            "previously_written_here": any(c.get("previously_written_here")
                                           for c in slot["changes"]),
            "users": {"definite": by.get("definite", 0), "possible": by.get("possible", 0)},
            "in_scope_users": in_scope_users,
        })
    contracts = []
    for index, c in enumerate(profile.get("contract_changes", []), 1):
        detail = " ".join(str(c[k]) for k in ("parameter", "attribute", "key") if c.get(k))
        contracts.append({
            "id": f"C{index}", "kind": c["kind"], "symbol": c.get("symbol"),
            "detail": detail, "before": c.get("before"), "after": c.get("after"),
            "public": bool(c.get("public")),
            "edit": by_site[c["site"]]["id"] if c.get("site") in by_site else None,
        })
    gaps = [{"id": f"G{index}", "kind": g["kind"], "source": g["source"],
             "where": g.get("site") or g.get("stable_id") or g.get("file")}
            for index, g in enumerate((g for g in profile["coverage"]["gaps"]
                                       if "addressed_by" not in g), 1)]
    for edit in edits:
        x = exposure.get(edit["site"])
        edit["reach"] = {
            "callers": x["callers"]["count"] if x else 0,
            "upstream": x["upstream"]["count"] if x else 0,
            "overrides": sum(1 for o in (x or {}).get("overrides", [])
                             if o["confidence"] != "weak"),
        } if edit["kind"] == "definition" else None
        loc = next((l for l in locations if l["id"] == edit.get("location")), None)
        edit["roles"] = sorted(loc["roles"]) if loc else []
        edit["conditional"] = loc.get("conditional") if loc else None

    return {
        "edits": edits,
        "state": state,
        "contracts": contracts,
        "gaps": gaps,
        "requirements_reached": requirements_reached(issue, edits),
        "call_graph": profile["coverage"].get("call_graph"),
        "breadth": profile["exposure_surface"]["breadth"],
    }


def requirements_reached(issue: dict, edits: list[dict]) -> dict:
    """Requirement id -> edits at a location serving it (directly, or as an
    option of one of its alternatives).  New code counts through its users.
    An edit outside the locations counts when it is linked to a serving
    location by a call, by a listed class inheriting it, or by being a method
    of a listed class."""
    loc_items: dict[str, set[str]] = {}
    for loc in issue["locations"]:
        loc_items[loc["id"]] = {i for r in loc["roles"].values() for i in r["items"]}
    alt_locs: dict[str, set[str]] = {}
    for alt in issue["alternatives"]:
        for option in alt["options"]:
            alt_locs.setdefault(alt["item_id"], set()).update(option["locations"])
    out = {}
    for req in issue["requirements"]:
        serving = {loc for loc, its in loc_items.items() if req["id"] in its} \
            | alt_locs.get(req["id"], set())
        hits = []
        for edit in edits:
            if edit["placement"] in IN_SCOPE and edit["location"] in serving:
                hits.append(edit["id"])
            elif edit["placement"] in IN_SCOPE | {"connected"} and any(
                    l["type"] in CALL_LINKS and l.get("location") in serving
                    and l["confidence"] in {"definite", "possible"} for l in edit["links"]):
                hits.append(f"{edit['id']} (via call)")
            elif edit["placement"] in IN_SCOPE | {"connected", "new_code_supporting"} and any(
                    l["type"] == "inherited_by" and l.get("location") in serving
                    and l["confidence"] in {"definite", "possible"} for l in edit["links"]):
                hits.append(f"{edit['id']} (via inheritance)")
            elif edit["placement"] in {"connected", "new_code_supporting"} and any(
                    l["type"] == "member_of_in_scope_class" and l.get("location") in serving
                    and l["confidence"] in {"definite", "possible"} for l in edit["links"]):
                hits.append(f"{edit['id']} (method of the listed class)")
        out[req["id"]] = hits
    return out


def _key_effects(effects: list[dict]) -> list[dict]:
    ranked = sorted(effects, key=lambda e: EFFECT_PRIORITY.get(e["kind"], 9))
    out = []
    for e in ranked[:MAX_EFFECTS]:
        guard = e["guards"][-1] if e["guards"] else None
        out.append({k: v for k, v in {
            "kind": e["kind"], "target": e.get("target"), "attribute": e.get("attribute"),
            "owner": e.get("owner"), "owner_confidence": e.get("owner_confidence"),
            "callee": e.get("callee"), "arguments": e.get("arguments"),
            "value": e.get("value"), "exception": e.get("exception"),
            "condition": guard["condition"] if guard else None,
            "sense": guard["sense"] if guard else None,
        }.items() if v is not None})
    return out


def _link(relation: str, loc: dict, confidence: str, detail: str) -> dict:
    return {"type": relation, "location": loc["id"], "confidence": confidence, "detail": detail}


def _dedupe(links: list[dict]) -> list[dict]:
    rank = {"definite": 0, "possible": 1, "weak": 2}
    best: dict[tuple, dict] = {}
    for link in links:
        key = (link["type"], link.get("location"), link.get("detail"))
        if key not in best or rank[link["confidence"]] < rank[best[key]["confidence"]]:
            best[key] = link
    return sorted(best.values(), key=lambda l: (rank[l["confidence"]], l["type"],
                                                str(l.get("location")), l["detail"]))
