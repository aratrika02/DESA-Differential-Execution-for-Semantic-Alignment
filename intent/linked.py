"""Unchanged code one step away from a patch's edits (fix a).

The pack shows each edited definition before and after.  That is often not
enough to read the edit: `if value.values_select:` means little without the
code that sets `values_select`, and a change to a property means little
without the code that reads it.  This module adds that one-step context.

One rule, applied identically to every arm, from that arm's own tree:

    1. callee          functions the edited code calls      (Stage 0 call graph)
    2. referenced      definitions the edit NEWLY names     (e.g. a class it now uses)
    3. attr_writer     code that sets an attribute the edit NEWLY reads
    4. property_user   code that reads/sets an edited property (name-based;
                       the call graph does not record attribute access)
    5. caller          direct callers of the edited code    (Stage 0 call graph)

Name-based groups (3, 4) are noisy for common names, so a group with more
than NAME_BASED_BODY_LIMIT hits per name is listed as names plus the one
matching line, not bodies.  At most MAX_BODIES bodies of at most
MAX_BODY_LINES lines are included; everything left out is listed by name.
Nothing here is a change made by the patch.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

MAX_BODIES = 15
MAX_BODY_LINES = 120
NAME_BASED_BODY_LIMIT = 4
MAX_NAMES = 120

GROUP_ORDER = ("callee", "referenced", "attr_writer", "property_user", "caller")


def _module_of(path: str) -> str:
    parts = path[:-3].split("/") if path.endswith(".py") else path.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _parse(path: Path):
    try:
        return ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (SyntaxError, ValueError, OSError):
        return None


def _snippet_tree(source: str):
    try:
        return ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return None


def _names_and_attrs(source: str) -> tuple[set[str], set[str]]:
    """Bare names loaded, and attribute names loaded, in one source snippet."""
    tree = _snippet_tree(source)
    if tree is None:
        return set(), set()
    names, attrs = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            attrs.add(node.attr)
    return names, attrs


class _Index:
    """Definition spans of one arm, for qname -> source and line -> qname."""

    def __init__(self, spans: dict[str, list[dict]], root: Path):
        self.spans = spans
        self.root = root
        self.by_file: dict[str, list[tuple[int, int, str]]] = {}
        for qname, items in spans.items():
            for item in items:
                span = item["span"]
                self.by_file.setdefault(span["file"], []).append(
                    (span["start_line"], span["end_line"], qname))

    def enclosing(self, file: str, line: int) -> str | None:
        best = None
        for start, end, qname in self.by_file.get(file, []):
            if start <= line <= end and (best is None or end - start < best[1] - best[0]):
                best = (start, end, qname)
        return best[2] if best else None

    def source(self, qname: str) -> tuple[str, str, bool] | None:
        items = self.spans.get(qname)
        if not items:
            return None
        span = items[0]["span"]
        path = self.root / span["file"]
        if not path.is_file():
            return None
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        body = lines[span["start_line"] - 1: span["end_line"]]
        truncated = len(body) > MAX_BODY_LINES
        return span["file"], "\n".join(body[:MAX_BODY_LINES]), truncated


def _import_map(tree, module: str, is_package: bool) -> dict[str, str]:
    """Local name -> qualified name for `from x import y` in one module."""
    mapping = {}
    parts = module.split(".")
    package = parts if is_package else parts[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                source = ".".join(base + ([node.module] if node.module else []))
            else:
                source = node.module or ""
            for alias in node.names:
                mapping[alias.asname or alias.name] = f"{source}.{alias.name}"
    return mapping


def _package_files(root: Path, packages: set[str]) -> list[Path]:
    files = []
    for package in sorted(packages):
        base = root / package
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if "/tests/" in rel or path.name.startswith("test_") or "/migrations/" in rel:
                continue
            files.append(path)
    return files


def _attribute_sites(files, root: Path, names: set[str]) -> dict[tuple[str, str], list[tuple[str, int, str]]]:
    """(attr, 'load'|'store') -> [(file, line, text)] for the given attribute names."""
    found: dict[tuple[str, str], list[tuple[str, int, str]]] = {}
    if not names:
        return found
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not any(f".{name}" in text for name in names):
            continue
        tree = _parse(path)
        if tree is None:
            continue
        rel = path.relative_to(root).as_posix()
        lines = text.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in names:
                mode = "store" if isinstance(node.ctx, (ast.Store, ast.Del)) else "load"
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                found.setdefault((node.attr, mode), []).append((rel, node.lineno, line))
    return found


def build_linked_code(stage0: dict, source_changes: list[dict], spans: dict,
                      arm_root: Path) -> dict:
    """The linked_code pack section for one arm.  Always the same shape."""
    section = {
        "rule": "unchanged code one step from the edit; see linked.py docstring",
        "bodies": [], "names_only": [], "omitted": [],
    }
    if not stage0:
        section["status"] = "not_available_without_stage0"
        return section
    section["status"] = "available"

    index = _Index(spans, arm_root)
    edited = {item["qname"] for item in stage0.get("edited_symbols", [])}
    shown = {entry["subject"] for entry in source_changes} | edited
    candidates: dict[str, dict] = {}       # qname -> record (first group wins)
    names_only: list[dict] = []

    def offer(qname, group, connected_to, why):
        if not qname or qname in shown or ".<" in qname:
            return
        record = candidates.setdefault(qname, {
            "qname": qname, "link": group, "connected_to": set(), "why": why})
        record["connected_to"].add(connected_to)

    # 1 and 5: Stage 0 call graph, direct edges only.
    for item in stage0.get("downstream_dependencies", []):
        if item.get("relation") == "callee" and item.get("role") == "production_source":
            offer(item["qname"], "callee", item["connected_to"],
                  f"called by {item['connected_to']}")
    callers = [item for item in stage0.get("affected_symbols", [])
               if item.get("relation") == "caller" and item.get("role") == "production_source"]

    # 2 and 3: what the edit newly names or newly reads.
    new_attrs: dict[str, set[str]] = {}
    for entry in source_changes:
        before_names, before_attrs = set(), set()
        for item in entry["before_definitions"]:
            n, a = _names_and_attrs(item["source"])
            before_names |= n
            before_attrs |= a
        for item in entry["after_definitions"]:
            names, attrs = _names_and_attrs(item["source"])
            file = item["file"]
            module = _module_of(file)
            tree = _parse(arm_root / file)
            imports = (_import_map(tree, module, file.endswith("__init__.py"))
                       if tree is not None else {})
            for name in sorted(names - before_names):
                for target in (imports.get(name), f"{module}.{name}"):
                    if target and target in spans:
                        offer(target, "referenced", entry["subject"],
                              f"newly referenced by {entry['subject']}")
                        break
            for attr in attrs - before_attrs:
                new_attrs.setdefault(attr, set()).add(entry["subject"])

    # 4: edited properties.
    property_names: dict[str, tuple[str, str]] = {}
    for item in stage0.get("edited_symbols", []):
        role = item.get("definition_role") or ""
        if role in {"property_getter", "property_setter", "property_deleter"}:
            mode = "load" if role == "property_getter" else "store"
            property_names[item["qname"].rsplit(".", 1)[-1]] = (mode, item["qname"])

    packages = {item["file"].split("/", 1)[0] for item in stage0.get("edited_symbols", [])
                if item.get("file") and "/" in item["file"]}
    files = _package_files(arm_root, packages)
    sites = _attribute_sites(files, arm_root, set(new_attrs) | set(property_names))

    def name_based(group, hits, connected_to, why):
        users = {}
        for file, line, text in hits:
            qname = index.enclosing(file, line)
            if qname and qname not in shown:
                users.setdefault(qname, (file, line, text))
        if len(users) <= NAME_BASED_BODY_LIMIT:
            for qname in sorted(users):
                offer(qname, group, connected_to, why)
        else:
            for qname, (file, line, text) in sorted(users.items()):
                names_only.append({"qname": qname, "link": group,
                                   "connected_to": [connected_to], "file": file,
                                   "line": line, "matching_line": text, "why": why})

    for attr in sorted(new_attrs):
        for subject in sorted(new_attrs[attr]):
            name_based("attr_writer", sites.get((attr, "store"), []), subject,
                       f"sets .{attr}, which {subject} newly reads (name match)")
    for name, (mode, qname) in sorted(property_names.items()):
        verb = "reads" if mode == "load" else "sets"
        name_based("property_user", sites.get((name, mode), []), qname,
                   f"{verb} .{name}, the edited property (name match)")

    for item in callers:
        offer(item["qname"], "caller", item["connected_to"],
              f"calls {item['connected_to']}")

    ordered = sorted(candidates.values(),
                     key=lambda r: (GROUP_ORDER.index(r["link"]), r["qname"]))
    for record in ordered:
        found = index.source(record["qname"])
        if found is None:
            continue
        file, source, truncated = found
        record = {**record, "connected_to": sorted(record["connected_to"])}
        if len(section["bodies"]) < MAX_BODIES:
            section["bodies"].append({**record, "file": file, "source": source,
                                      "truncated": truncated})
        else:
            section["omitted"].append({k: record[k] for k in ("qname", "link", "why")})
    section["names_only"] = names_only[:MAX_NAMES]
    if len(names_only) > MAX_NAMES:
        section["names_only_truncated"] = len(names_only) - MAX_NAMES
    return section
