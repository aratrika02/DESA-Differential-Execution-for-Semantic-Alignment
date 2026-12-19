"""Stage 2.8-2.10: the exposure surface -- unchanged code that may observe or
propagate an edit.  Never counted as directly edited.

Sources, all bounded:

    callers, upstream (depth <= 3), callees   Stage 0's CodeQL relations
    readers / writers of changed slots        state.py
    overrides / overridden_by                 class bases in base LibCST facts
                                              (same method name in a direct
                                              base class or a subclass)
    name_callers                              unchanged code calling `.name(`
                                              when exactly one definition has
                                              that name -- catches calls CodeQL
                                              cannot resolve (`clone.query.x()`)
    inherited_by                              subclasses that run this method
                                              without overriding it (or whose
                                              override calls super().name)
    public surfaces                           naming convention + contract changes
"""

from __future__ import annotations

import re

MAX_LISTED = 25
MAX_UPSTREAM_DISTANCE = 3
METHOD_ROLES = {"method", "property_getter", "property_setter", "classmethod", "staticmethod"}


def _brief(item: dict) -> dict:
    out = {"qname": item["qname"], "role": item.get("role"),
           "confidence": item.get("confidence", "possible")}
    for key in ("call_form", "reached_through", "min_distance", "relation"):
        if item.get(key) is not None:
            out[key] = item[key]
    return out


def _listed(items: list[dict]) -> dict:
    items = sorted(items, key=lambda i: (i.get("min_distance") or 0, i["qname"]))
    return {"count": len(items), "items": items[:MAX_LISTED], "truncated": len(items) > MAX_LISTED}


MAX_HIERARCHY_DEPTH = 3


def _short_base(base: str) -> str:
    return re.sub(r"\[.*$", "", base).rsplit(".", 1)[-1]


def overrides(site: dict, index) -> list[dict]:
    """Same-named methods up and down the class hierarchy (bounded depth).

    Upwards: the nearest ancestor on each base-class path that defines the
    method (`overrides`).  Downwards: subclasses, and their subclasses, that
    define it (`overridden_by`).  Classes are matched by short name, so a
    link is `possible` when that name is unambiguous -- or, downwards, when
    the subclass lists the parent among its bases -- and `weak` otherwise."""
    if site.get("definition_role") not in METHOD_ROLES or \
            site["placement"]["container_kind"] != "class":
        return []
    name = site["qname"].rsplit(".", 1)[-1]
    owner = site["placement"]["container"]
    out = []
    frontier = list(index.by_qname.get(owner, ()))
    seen = {owner}
    for _ in range(MAX_HIERARCHY_DEPTH):
        nxt = []
        for cls in frontier:
            for base in cls.bases:
                candidates = index.classes_named(_short_base(base))
                for base_cls in candidates:
                    if base_cls.qname in seen:
                        continue
                    seen.add(base_cls.qname)
                    methods = index.by_qname.get(f"{base_cls.qname}.{name}", ())
                    for method in methods:
                        out.append({"qname": method.qname, "stable_id": method.stable_id,
                                    "relationship": "overrides",
                                    "confidence": "possible" if len(candidates) == 1 else "weak"})
                    if not methods:
                        nxt.append(base_cls)        # keep climbing this path
        frontier = nxt
    parents = [owner.rsplit(".", 1)[-1]]
    visited = {owner}
    for _ in range(MAX_HIERARCHY_DEPTH):
        nxt = []
        for parent in parents:
            parent_unique = len(index.classes_named(parent)) == 1
            for child in sorted(index.children.get(parent, ())):
                for cls in index.classes_named(child):
                    if cls.qname in visited:
                        continue
                    if parent not in {_short_base(b) for b in cls.bases}:
                        continue
                    visited.add(cls.qname)
                    for method in index.by_qname.get(f"{cls.qname}.{name}", ()):
                        out.append({"qname": method.qname, "stable_id": method.stable_id,
                                    "relationship": "overridden_by",
                                    "confidence": "possible" if parent_unique else "weak"})
                    nxt.append(cls.name)
        parents = sorted(set(nxt))
    unique = {(o["stable_id"], o["relationship"]): o for o in out}
    return sorted(unique.values(), key=lambda o: (o["relationship"], o["qname"]))


# Too common to tie a call to one definition by name, even when only one
# definition in the code base happens to carry it.
GENERIC_METHOD_NAMES = {"get", "set", "run", "call", "save", "copy", "items", "keys", "values",
                        "update", "filter", "clear", "close", "open", "read", "write", "send",
                        "start", "stop", "reset", "apply", "check", "clean", "load", "dump",
                        "parse", "render", "format", "build", "setup", "handle", "process",
                        "execute", "append", "extend", "remove", "add", "pop", "join", "split"}
MIN_NAME_LENGTH = 4
MAX_INHERITED = 100


def _super_call(name: str) -> re.Pattern:
    return re.compile(r"\bsuper\s*\([^)]*\)\s*\.\s*" + re.escape(name) + r"\s*\(")


def name_callers(site: dict, index, texts, edited_ids: set[str], file_role,
                 known: set[str]) -> list[dict]:
    """Unchanged base code that calls this method as `.name(...)`.

    Only when exactly one definition in the whole code base has that name (so
    the call can only mean this method) and the name is not generic.  CodeQL
    misses calls whose receiver type it cannot infer, e.g. `clone.query.
    set_empty()`; this finds them by text.  `possible`, never `definite`."""
    if site.get("definition_role") not in METHOD_ROLES or site["change"] != "modified":
        return []
    name = site["qname"].rsplit(".", 1)[-1]
    if (name.startswith("__") or len(name) < MIN_NAME_LENGTH or name in GENERIC_METHOD_NAMES
            or len(index.named(name)) != 1):
        return []
    pattern = re.compile(r"\.\s*" + re.escape(name) + r"\s*\(")
    found: dict[str, dict] = {}
    for file in index.files:
        if name not in texts.raw(file):
            continue
        for number, line in enumerate(texts.lines(file), 1):
            if name not in line or not pattern.search(line.split("#", 1)[0]):
                continue
            symbol = index.innermost(file, number, named_only=True)
            if symbol is None or symbol.stable_id in edited_ids or symbol.stable_id == site["id"] \
                    or symbol.qname in known:
                continue
            found.setdefault(symbol.stable_id, {
                "qname": symbol.qname, "role": file_role(file), "confidence": "possible",
                "call_form": "by_name"})
    return sorted(found.values(), key=lambda i: i["qname"])


def inherited_by(site: dict, index, texts) -> list[dict]:
    """Subclasses (bounded depth) that run this method: they do not define it,
    or their own version calls `super().name(...)`.  `AlterUniqueTogether`
    does not define `reduce`, so an edit to `ModelOperation.reduce` changes
    what `AlterUniqueTogether` does -- the class hierarchy is the link."""
    if site.get("definition_role") not in METHOD_ROLES or \
            site["placement"]["container_kind"] != "class":
        return []
    name = site["qname"].rsplit(".", 1)[-1]
    owner = site["placement"]["container"]
    calls_super = _super_call(name)
    out = []
    parents = [owner.rsplit(".", 1)[-1]]
    visited = {owner}
    for _ in range(MAX_HIERARCHY_DEPTH):
        nxt = []
        for parent in parents:
            parent_unique = len(index.classes_named(parent)) == 1
            for child in sorted(index.children.get(parent, ())):
                for cls in index.classes_named(child):
                    if cls.qname in visited or parent not in {_short_base(b) for b in cls.bases}:
                        continue
                    visited.add(cls.qname)
                    own = index.by_qname.get(f"{cls.qname}.{name}", ())
                    if own:
                        body = [l for m in own for l in texts.lines(m.file)[m.start - 1:m.end]]
                        if any(calls_super.search(l) for l in body):
                            nxt.append(cls.name)        # still reaches this method
                        continue                        # replaced: the chain stops here
                    out.append({"qname": cls.qname, "stable_id": cls.stable_id,
                                "relationship": "inherited_by",
                                "confidence": "possible" if parent_unique else "weak"})
                    nxt.append(cls.name)
        parents = sorted(set(nxt))
    out.sort(key=lambda o: o["qname"])
    return out[:MAX_INHERITED]


def build_exposure(stage0: dict, footprint: dict, slots: list[dict], contracts: list[dict],
                   base_index, patched_index, base_texts=None, patched_texts=None,
                   edited_ids: set[str] | None = None,
                   file_role=lambda f: None) -> tuple[dict, list[dict]]:
    gaps = []
    status = stage0.get("coverage", {}).get("codeql_status")
    if status != "available":
        gaps.append({"kind": "call_graph_unavailable",
                     "reason": f"Stage 0 CodeQL status is {status!r}; callers and callees "
                               "are not known, so exposure is a lower bound"})
    affected = stage0.get("affected_symbols", [])
    downstream = stage0.get("downstream_dependencies", [])
    per_site = []
    for site in footprint["sites"]:
        if site["kind"] != "definition" or not site["behavioural"]:
            continue
        sid = site["id"]
        linked = [a for a in affected if sid in a.get("connected_to_stable_ids", [])]
        callers = [_brief(a) for a in linked if a["relation"] == "caller"]
        upstream = [_brief(a) for a in linked if a["relation"] == "upstream_reachable"
                    and (a.get("min_distance") or 1) <= MAX_UPSTREAM_DISTANCE]
        callees = [_brief(d) for d in downstream if sid in d.get("connected_to_stable_ids", [])]
        index = base_index if site["change"] != "added" else patched_index
        texts = base_texts if site["change"] != "added" else patched_texts
        entry = {
            "site": sid, "symbol": site["qname"], "public": site["public"],
            "callers": _listed(callers), "upstream": _listed(upstream),
            "callees": _listed(callees), "overrides": overrides(site, index),
        }
        if base_texts is not None and patched_texts is not None:
            entry["name_callers"] = _listed(name_callers(
                site, base_index, base_texts, edited_ids or set(), file_role,
                {c["qname"] for c in callers}))
            entry["inherited_by"] = inherited_by(site, index, texts)
        per_site.append(entry)
    per_site.sort(key=lambda s: s["site"])

    all_callers = {a["qname"] for a in affected if a["relation"] == "caller"}
    all_upstream = {a["qname"] for a in affected if a["relation"] == "upstream_reachable"
                    and (a.get("min_distance") or 1) <= MAX_UPSTREAM_DISTANCE}
    public_callers = sorted({a["qname"] for a in affected
                             if a.get("role") == "production_source" and _public(a["qname"])})
    readers = {c: 0 for c in ("definite", "possible", "weak")}
    for slot in slots:
        for c, n in slot.get("users", {}).get("definitions_by_confidence", {}).items():
            readers[c] += n
    public_sites = [s for s in footprint["sites"] if s["kind"] == "definition"
                    and s["behavioural"] and s["public"]]
    surfaces = []
    for site in public_sites:
        name = site["qname"].rsplit(".", 1)[-1]
        reason = ("public property" if site["definition_role"] in {"property_getter",
                                                                     "property_setter"}
                  else "constructor" if name == "__init__"
                  else "public class" if site["definition_kind"] == "class"
                  else f"public {site['definition_role'] or 'definition'}")
        surfaces.append({"kind": "public_definition_touched", "site": site["id"],
                         "symbol": site["qname"], "reason": reason, "change": site["change"],
                         "confidence": "definite"})
    for change in contracts:
        if change.get("public") and change["kind"] not in {"definition_added"}:
            surfaces.append({"kind": "public_contract_changed", "site": change.get("site"),
                             "symbol": change.get("symbol"), "reason": change["kind"],
                             "confidence": "definite"})
    surfaces.sort(key=lambda s: (s["symbol"] or "", s["kind"], s["reason"]))
    exposure = {
        "per_site": per_site,
        "public_surfaces": surfaces,
        "breadth": {
            "direct_callers": len(all_callers),
            "upstream_within_3": len(all_upstream),
            "callees": len({d["qname"] for d in downstream}),
            "public_production_callers": len(public_callers),
            "slot_users_by_confidence": readers,
            "overrides": sum(1 for s in per_site for o in s["overrides"]
                             if o["relationship"] == "overrides"),
            "overridden_by": sum(1 for s in per_site for o in s["overrides"]
                                 if o["relationship"] == "overridden_by"),
            "name_callers": sum(s.get("name_callers", {}).get("count", 0) for s in per_site),
            "inherited_by": sum(len(s.get("inherited_by", [])) for s in per_site),
            "public_definitions_touched": len(public_sites),
            "call_graph": status or "unknown",
        },
    }
    return exposure, gaps


def _public(qname: str) -> bool:
    return not any(p.startswith("_") and not (p.startswith("__") and p.endswith("__"))
                   for p in qname.split("."))
