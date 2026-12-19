"""Stage 2.2: contract changes -- how other code may use a definition.

Everything here is read from syntax, so every record is `definite`:

- functions: parameters (kind, order, defaults, annotations), return
  annotation, decorators, sync/async;
- classes: bases, class keywords (metaclass=...), decorators, and class-level
  settings (`option_spec = {...}`) down to individual dict keys;
- definitions added or removed, and definitions whose ROLE changed (a method
  became a property, a property became a plain class attribute);
- module level: module constants and `__all__`.

Body behaviour is not a contract; that is `effects.py`.
"""

from __future__ import annotations

import ast

from .footprint import is_public, parse_stable_id
from .sources import Sources, short, text

FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------

def contract_changes(footprint: dict, base: Sources, patched: Sources, base_index,
                     patched_index) -> tuple[list[dict], list[dict]]:
    """Returns (changes, gaps)."""
    changes: list[dict] = []
    gaps: list[dict] = []
    sites = [s for s in footprint["sites"] if s["kind"] == "definition"]
    for site in sites:
        if site["change"] == "added":
            changes.append(_record("definition_added", site, role=site["definition_role"]))
            continue
        if site["change"] == "removed":
            changes.append(_record("definition_removed", site, role=site["definition_role"]))
            continue
        before, problem_b = base.node(site["before_span"], site["definition_kind"])
        after, problem_a = patched.node(site["after_span"], site["definition_kind"])
        for problem in {problem_b, problem_a} - {None}:
            gaps.append({"kind": "definition_not_located", "site": site["id"], "reason": problem})
        if before is None or after is None:
            continue
        if isinstance(before, ast.ClassDef) and isinstance(after, ast.ClassDef):
            changes += _class_changes(site, before, after)
        elif isinstance(before, (*FUNCTION_NODES, ast.Lambda)) and \
                isinstance(after, (*FUNCTION_NODES, ast.Lambda)):
            changes += _function_changes(site, before, after)
    changes += _role_changes(sites, base, patched, base_index, patched_index)
    module_changes, module_gaps = _module_changes(footprint, base, patched)
    changes += module_changes
    gaps += module_gaps
    changes.sort(key=lambda c: (c.get("symbol") or c.get("file") or "", c["kind"],
                                str(c.get("parameter") or c.get("attribute") or ""),
                                str(c.get("key") or "")))
    return changes, gaps


def _record(kind: str, site: dict | None = None, **fields) -> dict:
    out = {"kind": kind, "confidence": "definite"}
    if site is not None:
        out.update({"site": site["id"], "symbol": site["qname"], "public": site["public"]})
    out.update({k: v for k, v in fields.items() if v is not None})
    return out


# --------------------------------------------------------------------------
# functions
# --------------------------------------------------------------------------

def signature(node) -> dict:
    args = node.args
    params = []
    positional = list(args.posonlyargs) + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    for index, (arg, default) in enumerate(zip(positional, defaults)):
        params.append({"name": arg.arg,
                       "kind": "positional_only" if index < len(args.posonlyargs) else "positional",
                       "default": text(default) if default is not None else None,
                       "annotation": text(arg.annotation) if getattr(arg, "annotation", None) else None})
    if args.vararg:
        params.append({"name": args.vararg.arg, "kind": "var_positional", "default": None,
                       "annotation": text(args.vararg.annotation) if args.vararg.annotation else None})
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        params.append({"name": arg.arg, "kind": "keyword_only",
                       "default": text(default) if default is not None else None,
                       "annotation": text(arg.annotation) if arg.annotation else None})
    if args.kwarg:
        params.append({"name": args.kwarg.arg, "kind": "var_keyword", "default": None,
                       "annotation": text(args.kwarg.annotation) if args.kwarg.annotation else None})
    if isinstance(node, ast.Lambda):
        return {"params": params, "returns": None, "decorators": [], "async": False}
    return {
        "params": params,
        "returns": text(node.returns) if node.returns else None,
        "decorators": [text(d) for d in node.decorator_list],
        "async": isinstance(node, ast.AsyncFunctionDef),
    }


def _function_changes(site: dict, before, after) -> list[dict]:
    a, b = signature(before), signature(after)
    out: list[dict] = []
    old = {p["name"]: p for p in a["params"]}
    new = {p["name"]: p for p in b["params"]}
    for name in old.keys() - new.keys():
        p = old[name]
        out.append(_record("parameter_removed", site, parameter=name, parameter_kind=p["kind"],
                           before=p["default"]))
    for name in new.keys() - old.keys():
        p = new[name]
        required = p["default"] is None and p["kind"] in {"positional", "positional_only",
                                                          "keyword_only"}
        out.append(_record("parameter_added", site, parameter=name, parameter_kind=p["kind"],
                           after=p["default"], required=required))
    for name in old.keys() & new.keys():
        p, q = old[name], new[name]
        if p["kind"] != q["kind"]:
            out.append(_record("parameter_kind_changed", site, parameter=name,
                               before=p["kind"], after=q["kind"]))
        if p["default"] != q["default"]:
            kind = ("default_added" if p["default"] is None else
                    "default_removed" if q["default"] is None else "default_value_changed")
            out.append(_record(kind, site, parameter=name, before=p["default"], after=q["default"]))
        if p["annotation"] != q["annotation"]:
            out.append(_record("parameter_annotation_changed", site, parameter=name,
                               before=p["annotation"], after=q["annotation"]))
    order_a = [p["name"] for p in a["params"] if p["kind"] in {"positional", "positional_only"}
               and p["name"] in new]
    order_b = [p["name"] for p in b["params"] if p["kind"] in {"positional", "positional_only"}
               and p["name"] in old]
    if order_a != order_b:
        out.append(_record("parameters_reordered", site, before=",".join(order_a),
                           after=",".join(order_b)))
    if a["returns"] != b["returns"]:
        out.append(_record("return_annotation_changed", site, before=a["returns"],
                           after=b["returns"]))
    if a["async"] != b["async"]:
        out.append(_record("sync_async_changed", site,
                           before="async" if a["async"] else "sync",
                           after="async" if b["async"] else "sync"))
    out += _list_diff(site, "decorator", a["decorators"], b["decorators"])
    return out


def _list_diff(site: dict, noun: str, before: list[str], after: list[str]) -> list[dict]:
    out = []
    for item in sorted(set(before) - set(after)):
        out.append(_record(f"{noun}_removed", site, before=item))
    for item in sorted(set(after) - set(before)):
        out.append(_record(f"{noun}_added", site, after=item))
    return out


# --------------------------------------------------------------------------
# classes
# --------------------------------------------------------------------------

def class_settings(node: ast.ClassDef) -> dict[str, ast.AST]:
    """Class-level assignments: {attribute name: value node}."""
    out: dict[str, ast.AST] = {}
    for stmt in node.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            out[stmt.target.id] = stmt.value if stmt.value is not None else ast.Constant(...)
    return out


def _other_statements(node: ast.ClassDef) -> list[str]:
    out = []
    for index, stmt in enumerate(node.body):
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                             ast.Assign, ast.AnnAssign, ast.Pass)):
            continue
        if index == 0 and isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) \
                and isinstance(stmt.value.value, str):
            continue                                      # docstring
        out.append(short(text(stmt)))
    return out


def _class_changes(site: dict, before: ast.ClassDef, after: ast.ClassDef) -> list[dict]:
    out: list[dict] = []
    bases_a = [text(b) for b in before.bases]
    bases_b = [text(b) for b in after.bases]
    out += _list_diff(site, "base_class", bases_a, bases_b)
    kw_a = [f"{k.arg or '**'}={text(k.value)}" for k in before.keywords]
    kw_b = [f"{k.arg or '**'}={text(k.value)}" for k in after.keywords]
    out += _list_diff(site, "class_keyword", kw_a, kw_b)
    out += _list_diff(site, "decorator", [text(d) for d in before.decorator_list],
                      [text(d) for d in after.decorator_list])
    old, new = class_settings(before), class_settings(after)
    for name in sorted(old.keys() - new.keys()):
        out.append(_record("class_attribute_removed", site, attribute=name,
                           before=short(text(old[name]))))
    for name in sorted(new.keys() - old.keys()):
        out.append(_record("class_attribute_added", site, attribute=name,
                           after=short(text(new[name]))))
    for name in sorted(old.keys() & new.keys()):
        out += _value_changes(site, name, old[name], new[name])
    stmts_a, stmts_b = _other_statements(before), _other_statements(after)
    for item in sorted(set(stmts_a) - set(stmts_b)):
        out.append(_record("class_statement_removed", site, before=item))
    for item in sorted(set(stmts_b) - set(stmts_a)):
        out.append(_record("class_statement_added", site, after=item))
    return out


def _value_changes(site: dict | None, name: str, old: ast.AST, new: ast.AST,
                   kind_prefix: str = "class_attribute", **extra) -> list[dict]:
    if text(old) == text(new):
        return []
    if isinstance(old, ast.Dict) and isinstance(new, ast.Dict) and \
            None not in old.keys and None not in new.keys:
        a = {text(k): v for k, v in zip(old.keys, old.values)}
        b = {text(k): v for k, v in zip(new.keys, new.values)}
        out = []
        for key in sorted(a.keys() - b.keys()):
            out.append(_record(f"{kind_prefix}_entry_removed", site, attribute=name, key=key,
                               before=short(text(a[key])), **extra))
        for key in sorted(b.keys() - a.keys()):
            out.append(_record(f"{kind_prefix}_entry_added", site, attribute=name, key=key,
                               after=short(text(b[key])), **extra))
        for key in sorted(a.keys() & b.keys()):
            if text(a[key]) != text(b[key]):
                out.append(_record(f"{kind_prefix}_entry_changed", site, attribute=name, key=key,
                                   before=short(text(a[key])), after=short(text(b[key])),
                                   **extra))
        return out
    return [_record(f"{kind_prefix}_changed", site, attribute=name,
                    before=short(text(old)), after=short(text(new)), **extra)]


# --------------------------------------------------------------------------
# role changes: method <-> property <-> class attribute
# --------------------------------------------------------------------------

def _role_changes(sites, base: Sources, patched: Sources, base_index, patched_index) -> list[dict]:
    out = []
    removed = [s for s in sites if s["change"] == "removed"]
    added = [s for s in sites if s["change"] == "added"]
    added_by_qname: dict[str, list[dict]] = {}
    for s in added:
        added_by_qname.setdefault(s["qname"], []).append(s)
    for gone in removed:
        for new in added_by_qname.get(gone["qname"], []):
            if new["definition_role"] != gone["definition_role"]:
                out.append({"kind": "definition_role_changed", "confidence": "definite",
                            "site": new["id"], "symbol": new["qname"], "public": new["public"],
                            "before": gone["definition_role"], "after": new["definition_role"]})
    # A definition removed while its class now assigns the same name (or the
    # reverse): a descriptor contract change, e.g. property -> class attribute.
    for gone in removed:
        if gone["definition_kind"] != "function":
            continue
        container = gone["placement"]["container"]
        name = gone["qname"].rsplit(".", 1)[-1]
        if gone["qname"] in added_by_qname:
            continue
        settings = _settings_of(container, patched, patched_index)
        if name in settings:
            out.append({"kind": "descriptor_contract_changed", "confidence": "definite",
                        "site": gone["id"], "symbol": gone["qname"], "public": gone["public"],
                        "before": gone["definition_role"], "after": "class_attribute",
                        "value": short(text(settings[name]))})
    for new in added:
        if new["definition_kind"] != "function" or any(
                g["qname"] == new["qname"] for g in removed):
            continue
        container = new["placement"]["container"]
        name = new["qname"].rsplit(".", 1)[-1]
        before_settings = _settings_of(container, base, base_index)
        after_settings = _settings_of(container, patched, patched_index)
        if name in before_settings and name not in after_settings:
            out.append({"kind": "descriptor_contract_changed", "confidence": "definite",
                        "site": new["id"], "symbol": new["qname"], "public": new["public"],
                        "before": "class_attribute", "after": new["definition_role"],
                        "value": short(text(before_settings[name]))})
    return out


def _settings_of(container: str, sources: Sources, index) -> dict:
    classes = [s for s in index.by_qname.get(container, ()) if s.kind == "class"]
    if len(classes) != 1:
        return {}
    cls = classes[0]
    node, _ = sources.node({"file": cls.file, "start_line": cls.start, "end_line": cls.end},
                           "class")
    return class_settings(node) if isinstance(node, ast.ClassDef) else {}


# --------------------------------------------------------------------------
# module level: constants, __all__, imports
# --------------------------------------------------------------------------

def module_level(tree: ast.Module | None) -> tuple[dict[str, ast.AST], set[str]]:
    """Module-level assignments and imports, including those inside top-level
    `if`/`try` blocks (conditional imports), but not inside definitions."""
    settings: dict[str, ast.AST] = {}
    imports: set[str] = set()

    def visit(body):
        for stmt in body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        settings[target.id] = stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) \
                    and stmt.value is not None:
                settings[stmt.target.id] = stmt.value
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    imports.add(f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else ""))
            elif isinstance(stmt, ast.ImportFrom):
                module = "." * stmt.level + (stmt.module or "")
                for alias in stmt.names:
                    imports.add(f"from {module} import {alias.name}"
                                + (f" as {alias.asname}" if alias.asname else ""))
            elif isinstance(stmt, ast.If):
                visit(stmt.body)
                visit(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                visit(stmt.body)
                for handler in stmt.handlers:
                    visit(handler.body)
                visit(stmt.orelse)
                visit(stmt.finalbody)

    if tree is not None:
        visit(tree.body)
    return settings, imports


def _module_changes(footprint: dict, base: Sources, patched: Sources):
    """Module constants, `__all__` and imports of every changed production
    Python file.  Returns (contract changes + import changes, gaps)."""
    out, gaps = [], []
    for item in footprint["files"]:
        if item["role"] != "production_source" or not item["path"].endswith((".py", ".pyi")):
            continue
        path, old_path = item["path"], item.get("old_path") or item["path"]
        a = base.file(old_path) if item["change"] != "added" else None
        b = patched.file(path) if item["change"] != "deleted" else None
        for parsed in (a, b):
            if parsed is not None and parsed.tree is None and parsed.error != "file missing":
                gaps.append({"kind": "unparsed_file", "file": parsed.path, "reason": parsed.error})
        settings_a, imports_a = module_level(a.tree if a else None)
        settings_b, imports_b = module_level(b.tree if b else None)
        for imp in sorted(imports_a - imports_b):
            out.append({"kind": "import_removed", "confidence": "definite", "file": path,
                        "before": imp})
        for imp in sorted(imports_b - imports_a):
            out.append({"kind": "import_added", "confidence": "definite", "file": path,
                        "after": imp})
        module = path[:-3].replace("/", ".").removesuffix(".__init__")
        for name in sorted(settings_a.keys() - settings_b.keys()):
            out.append({"kind": "module_attribute_removed", "confidence": "definite",
                        "file": path, "symbol": f"{module}.{name}", "attribute": name,
                        "public": not name.startswith("_"),
                        "before": short(text(settings_a[name]))})
        for name in sorted(settings_b.keys() - settings_a.keys()):
            out.append({"kind": "module_attribute_added", "confidence": "definite",
                        "file": path, "symbol": f"{module}.{name}", "attribute": name,
                        "public": not name.startswith("_"),
                        "after": short(text(settings_b[name]))})
        for name in sorted(settings_a.keys() & settings_b.keys()):
            changed = _value_changes(None, name, settings_a[name], settings_b[name],
                                     kind_prefix="exports" if name == "__all__"
                                     else "module_attribute",
                                     file=path, symbol=f"{module}.{name}",
                                     public=not name.startswith("_"))
            out += changed
    return out, gaps
