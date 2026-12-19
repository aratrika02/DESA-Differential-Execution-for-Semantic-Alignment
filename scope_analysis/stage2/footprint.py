"""Stage 2.1: the direct edit footprint, imported from Stage 0.

Stage 0 is authoritative for WHAT was edited (files, hunks, edited
definitions, file-scope statements).  Stage 2 does not rediscover any of it;
it only adds what later comparison needs:

- placement: the module and container a definition sits in, and whether that
  container is a class, a function or the module;
- for an ADDED definition, where the patched tree refers to it.  New code
  cannot appear in a scope computed from the base commit, so it has to be
  judged by where it was put and what uses it.
"""

from __future__ import annotations

import re

from ..stage1.symbols import SymbolIndex

NON_BEHAVIOURAL = {"documentation_only", "formatting_only"}
MAX_REFERENCES = 20


def parse_stable_id(stable_id: str) -> dict:
    parts = stable_id.split("|")
    if len(parts) != 6:
        return {}
    module, container, qname, kind, role, occurrence = parts
    return {"module": module, "container": container, "qname": qname,
            "kind": kind, "role": role, "occurrence": occurrence}


def is_public(qname: str, module: str) -> bool:
    local = qname[len(module):].strip(".").split(".") if module and qname.startswith(module) \
        else qname.split(".")
    return not any(p.startswith("_") and not (p.startswith("__") and p.endswith("__"))
                   for p in local)


def container_kind(container: str, module: str, index: SymbolIndex) -> str:
    if not container or container == module:
        return "module"
    kinds = {s.kind for s in index.by_qname.get(container, ())}
    if "class" in kinds:
        return "class"
    if kinds:
        return "function"
    return "unknown"


def build_footprint(stage0: dict, base_index: SymbolIndex, patched_index: SymbolIndex,
                    patched_texts) -> dict:
    roles = {f["path"]: f["role"] for f in stage0.get("file_changes", [])}
    sites = []
    for site in stage0.get("edit_sites", []):
        if site.get("kind") == "definition":
            sites.append(_definition_site(site, base_index, patched_index, patched_texts))
        else:
            sites.append(_file_site(site, roles))
    sites.sort(key=lambda s: (s["file"] or "", s["kind"], s["id"]))
    files = [{
        "path": f["path"], "old_path": f.get("old_path"), "change": f["change"],
        "role": f["role"], "structurally_analysed": f.get("structurally_analysed", False),
        "analysis_reason": f.get("analysis_reason"),
    } for f in stage0.get("file_changes", [])]
    files.sort(key=lambda f: f["path"])
    definition_sites = [s for s in sites if s["kind"] == "definition"]
    return {
        "files": files,
        "sites": sites,
        "counts": {
            "files_changed": len(files),
            "production_files": sum(f["role"] == "production_source" for f in files),
            "edit_sites": len(sites),
            "definition_sites": len(definition_sites),
            "file_scope_sites": len(sites) - len(definition_sites),
            "behavioural_definition_sites": sum(s["behavioural"] for s in definition_sites),
            "added_definitions": sum(s["change"] == "added" for s in definition_sites),
            "removed_definitions": sum(s["change"] == "removed" for s in definition_sites),
        },
    }


def _definition_site(site: dict, base_index: SymbolIndex, patched_index: SymbolIndex,
                     patched_texts) -> dict:
    ident = parse_stable_id(site["stable_id"])
    module, container = ident.get("module", ""), ident.get("container", "")
    side_index = base_index if site["change"] == "removed" else patched_index
    span = site.get("after_span") or site.get("before_span") or {}
    record = {
        "id": site["stable_id"],
        "kind": "definition",
        "qname": site["qname"],
        "definition_kind": site.get("definition_kind"),
        "definition_role": site.get("definition_role"),
        "change": site["change"],
        "behavioural": site["change"] not in NON_BEHAVIOURAL,
        "facets": sorted(site.get("facets", [])),
        "file": span.get("file"),
        "before_span": _span(site.get("before_span")),
        "after_span": _span(site.get("after_span")),
        "placement": {
            "module": module,
            "container": container,
            "container_kind": container_kind(container, module, side_index),
        },
        "public": is_public(site["qname"], module)
        and site.get("definition_role") not in {"lambda", "nested_function"}
        and site.get("definition_kind") != "lambda",
    }
    if site["change"] == "added":
        record["referenced_from"] = references(site, patched_index, patched_texts)
    return record


def _file_site(site: dict, roles: dict) -> dict:
    span = site.get("after_span") or site.get("before_span") or {}
    role = roles.get(span.get("file"), "unknown")
    return {
        "id": site["stable_id"],
        "kind": "file_scope",
        "qname": None,
        "definition_kind": None,
        "definition_role": None,
        "change": site.get("change", "modified"),
        "behavioural": site.get("edit_nature") not in {"whitespace", "documentation"}
        and role == "production_source",
        "file_role": role,
        "facets": sorted(site.get("facets", [])),
        "file": span.get("file"),
        "before_span": _span(site.get("before_span")),
        "after_span": _span(site.get("after_span")),
        "statement_kinds": sorted(site.get("statement_kinds", [])),
        "edit_nature": site.get("edit_nature"),
    }


def _span(span: dict | None) -> dict | None:
    if not span:
        return None
    return {"file": span["file"], "start_line": span["start_line"], "end_line": span["end_line"]}


def references(site: dict, index: SymbolIndex, texts) -> dict:
    """Where the patched tree mentions a newly added definition's name.

    Name-based (no type information), so every hit is `possible` at best; a
    hit in the same module as the new definition is likelier to be it."""
    name = site["qname"].rsplit(".", 1)[-1]
    if name.startswith("<") or len(name) < 3:
        return {"status": "not_searched", "reason": "anonymous or very short name", "hits": []}
    own = site.get("after_span") or {}
    module = parse_stable_id(site["stable_id"]).get("module", "")
    pattern = re.compile(r"(?<![\w])" + re.escape(name) + r"(?![\w])")
    hits: dict[str, dict] = {}
    total = 0
    for file in index.files:
        raw = texts.raw(file)
        if name not in raw:
            continue
        for number, line in enumerate(texts.lines(file), 1):
            if not pattern.search(line):
                continue
            if file == own.get("file") and own.get("start_line", 0) <= number <= own.get("end_line", -1):
                continue                      # the definition itself
            stripped = line.strip()
            if stripped.startswith(("#", "import ", "from ")):
                continue
            total += 1
            symbol = index.innermost(file, number, named_only=True)
            where = symbol.qname if symbol else f"{file} (module level)"
            key = symbol.stable_id if symbol else f"file|{file}"
            usage = "call" if re.search(re.escape(name) + r"\s*\(", line) else "reference"
            entry = hits.setdefault(key, {
                "qname": where, "stable_id": symbol.stable_id if symbol else None,
                "file": file, "usage": usage,
                "confidence": "possible" if symbol and symbol.module == module else "weak",
            })
            if usage == "call":
                entry["usage"] = "call"
    ordered = sorted(hits.values(), key=lambda h: (h["confidence"] != "possible", h["qname"]))
    return {"status": "searched", "total_mentions": total,
            "hits": ordered[:MAX_REFERENCES], "truncated": len(ordered) > MAX_REFERENCES}
