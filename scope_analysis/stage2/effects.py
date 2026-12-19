"""Stage 2.3-2.7: what an edited definition does, and under which conditions.

For each edited function or lambda, the base and patched versions are read
with `ast` and turned into a list of EFFECTS, each tagged with the conditions
it sits under (its guards):

    attribute_write   self._iterable_class = ValuesIterable
    attribute_mutate  self.items.append(x) / self.cache[k] = v / self.n += 1
    attribute_delete  del self.cache
    local_assign      table = model._meta.db_table
    call              Table(model._meta.db_table, self.quote_name)
    return / yield    shape + canonical text
    raise             ValueError
    catch             except (KeyError, TypeError)
    assert            assert x is not None

Nested definitions (inner functions, lambdas, classes) are NOT entered: they
are edit sites of their own.  Comparing the two effect lists gives the
effects a patch added and removed, and from those a CHANGE CONDITION:

    new_condition       every changed effect sits under a condition that
                        exists on one side only (the patch added a branch,
                        or deleted one); behaviour elsewhere is untouched
    existing_condition  every changed effect sits under some condition, but
                        not all of those conditions are new
    unconditional       at least one changed effect runs whatever the
                        conditions (or the change could not be attributed
                        to any effect -- conservative)
    nested_only         the definition changed only through nested
                        definitions, which are reported as their own sites
    non_behavioural     comments, docstrings or formatting only
    new_definition / removed_definition / class_definition / module_level

This is syntax, not execution: a guard records that an effect is written
under a condition, not that the condition is ever true.
"""

from __future__ import annotations

import ast
import json
from collections import Counter
from dataclasses import dataclass

from .sources import Sources, shape, short, text

MUTATING_METHODS = {"append", "extend", "insert", "add", "update", "pop", "popitem",
                    "remove", "discard", "clear", "setdefault", "sort", "reverse"}
DYNAMIC_ATTRIBUTE_CALLS = {"getattr", "setattr", "delattr", "hasattr"}
NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


@dataclass(frozen=True)
class Guard:
    condition: str
    # when_true, when_false, loop_body, loop_else, on_exception, no_exception,
    # case, or `test`: evaluated while deciding the condition itself (a call
    # in `if hasattr(x, "y"):` exists only because the condition does)
    sense: str

    def as_dict(self) -> dict:
        return {"condition": self.condition, "sense": self.sense}


# --------------------------------------------------------------------------
# effect extraction
# --------------------------------------------------------------------------

class _Collector:
    def __init__(self, self_name: str | None):
        self.self_name = self_name
        self.effects: list[dict] = []
        self.dynamic: list[str] = []
        self.conditions: set[str] = set()

    # -- helpers --
    def emit(self, guards: tuple[Guard, ...], kind: str, **fields) -> None:
        record = {"kind": kind, **{k: v for k, v in fields.items() if v is not None},
                  "guards": [g.as_dict() for g in guards]}
        self.effects.append(record)

    def expression(self, node, guards) -> None:
        """Calls, yields and dynamic attribute access inside an expression,
        without entering nested definitions.  An inline `a if c else b` is a
        condition like an `if` statement: each branch gets its own guard."""
        if node is None or isinstance(node, NESTED):
            return
        if isinstance(node, ast.IfExp):
            condition = short(text(node.test))
            self.conditions.add(condition)
            self.expression(node.test, guards + (Guard(condition, "test"),))
            self.expression(node.body, guards + (Guard(condition, "when_true"),))
            self.expression(node.orelse, guards + (Guard(condition, "when_false"),))
            return
        self._record(node, guards)
        for child in ast.iter_child_nodes(node):
            self.expression(child, guards)

    def _record(self, sub, guards) -> None:
        """One call or yield (sub-expressions are visited by `expression`)."""
        if isinstance(sub, ast.Call):
            callee = text(sub.func)
            name = sub.func.id if isinstance(sub.func, ast.Name) else None
            if name in DYNAMIC_ATTRIBUTE_CALLS and len(sub.args) >= 2 and \
                    not isinstance(sub.args[1], ast.Constant):
                self.dynamic.append(short(text(sub)))
            if isinstance(sub.func, ast.Attribute) and sub.func.attr in MUTATING_METHODS \
                    and isinstance(sub.func.value, ast.Attribute):
                self._attribute(guards, "attribute_mutate", sub.func.value,
                                value=short(text(sub)))
            args = [text(a) for a in sub.args] + \
                [f"{k.arg}={text(k.value)}" if k.arg else f"**{text(k.value)}"
                 for k in sub.keywords]
            self.emit(guards, "call", callee=short(callee, 80),
                      arguments=short(", ".join(args)))
        elif isinstance(sub, (ast.Yield, ast.YieldFrom)):
            value = sub.value
            self.emit(guards, "yield", value_shape=shape(value),
                      value=short(text(value)) if value is not None else None,
                      delegated=isinstance(sub, ast.YieldFrom) or None)

    def _attribute(self, guards, kind: str, target: ast.Attribute, **fields) -> None:
        base = text(target.value)
        self.emit(guards, kind, target=short(text(target), 80), base=short(base, 60),
                  attribute=target.attr, **fields)

    def target(self, node, value, guards, augmented: bool = False) -> None:
        if isinstance(node, (ast.Tuple, ast.List)):
            for element in node.elts:
                self.target(element, None, guards, augmented)
            return
        if isinstance(node, ast.Starred):
            self.target(node.value, None, guards, augmented)
            return
        for leaf, leaf_guards in _leaves(value, guards):
            value_fields = {"value_shape": shape(leaf) if leaf is not None else None,
                            "value": _value_text(leaf)}
            if isinstance(node, ast.Attribute):
                self._attribute(leaf_guards, "attribute_mutate" if augmented else "attribute_write",
                                node, **value_fields)
            elif isinstance(node, ast.Subscript):
                if isinstance(node.value, ast.Attribute):
                    self._attribute(leaf_guards, "attribute_mutate", node.value,
                                    key=short(text(node.slice), 60), **value_fields)
                else:
                    self.emit(leaf_guards, "item_assign", target=short(text(node), 80),
                              **value_fields)
            elif isinstance(node, ast.Name):
                self.emit(leaf_guards, "local_assign", target=node.id, **value_fields)

    # -- statements --
    def body(self, statements, guards: tuple[Guard, ...]) -> None:
        for stmt in statements:
            self.statement(stmt, guards)

    def statement(self, stmt, guards) -> None:
        if isinstance(stmt, NESTED):
            for decorator in getattr(stmt, "decorator_list", []):
                self.expression(decorator, guards)
            return
        if isinstance(stmt, ast.If):
            condition = short(text(stmt.test))
            self.conditions.add(condition)
            self.expression(stmt.test, guards + (Guard(condition, "test"),))
            self.body(stmt.body, guards + (Guard(condition, "when_true"),))
            self.body(stmt.orelse, guards + (Guard(condition, "when_false"),))
        elif isinstance(stmt, ast.While):
            condition = short(text(stmt.test))
            self.conditions.add(condition)
            self.expression(stmt.test, guards + (Guard(condition, "test"),))
            self.body(stmt.body, guards + (Guard(condition, "loop_body"),))
            self.body(stmt.orelse, guards + (Guard(condition, "loop_else"),))
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            condition = short(f"for {text(stmt.target)} in {text(stmt.iter)}")
            self.conditions.add(condition)
            self.expression(stmt.iter, guards + (Guard(condition, "test"),))
            self.body(stmt.body, guards + (Guard(condition, "loop_body"),))
            self.body(stmt.orelse, guards + (Guard(condition, "loop_else"),))
        elif isinstance(stmt, ast.Try) or type(stmt).__name__ == "TryStar":
            self.body(stmt.body, guards)
            for handler in stmt.handlers:
                caught = text(handler.type) if handler.type is not None else "BaseException"
                condition = f"except {caught}"
                self.conditions.add(condition)
                inner = guards + (Guard(condition, "on_exception"),)
                self.emit(guards, "catch", exception=short(caught, 80))
                self.body(handler.body, inner)
            if stmt.orelse:
                self.body(stmt.orelse, guards + (Guard("try", "no_exception"),))
            self.body(stmt.finalbody, guards)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                self.expression(item.context_expr, guards)
                if item.optional_vars is not None:
                    self.target(item.optional_vars, item.context_expr, guards)
            self.body(stmt.body, guards)
        elif type(stmt).__name__ == "Match":
            subject = short(text(stmt.subject))
            self.expression(stmt.subject, guards)
            for case in stmt.cases:
                condition = short(f"match {subject} case {text(case.pattern)}"
                                  + (f" if {text(case.guard)}" if case.guard else ""))
                self.conditions.add(condition)
                self.body(case.body, guards + (Guard(condition, "case"),))
        elif isinstance(stmt, ast.Return):
            if stmt.value is not None:
                self.expression(stmt.value, guards)
            for leaf, leaf_guards in _leaves(stmt.value, guards):
                self.emit(leaf_guards, "return", value_shape=shape(leaf),
                          value=short(text(leaf)) if leaf is not None else None)
        elif isinstance(stmt, ast.Raise):
            if stmt.exc is not None:
                self.expression(stmt.exc, guards)
            exc = stmt.exc
            name = text(exc.func) if isinstance(exc, ast.Call) else (text(exc) if exc else "re-raise")
            self.emit(guards, "raise", exception=short(name, 80))
        elif isinstance(stmt, ast.Assign):
            self.expression(stmt.value, guards)
            for target in stmt.targets:
                self.target(target, stmt.value, guards)
        elif isinstance(stmt, ast.AnnAssign):
            if stmt.value is not None:
                self.expression(stmt.value, guards)
                self.target(stmt.target, stmt.value, guards)
        elif isinstance(stmt, ast.AugAssign):
            self.expression(stmt.value, guards)
            self.target(stmt.target, stmt.value, guards, augmented=True)
        elif isinstance(stmt, ast.Delete):
            for target in stmt.targets:
                if isinstance(target, ast.Attribute):
                    self._attribute(guards, "attribute_delete", target)
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Attribute):
                    self._attribute(guards, "attribute_mutate", target.value,
                                    key=short(text(target.slice), 60), value="del")
        elif isinstance(stmt, ast.Assert):
            self.expression(stmt.test, guards)
            self.emit(guards, "assert", value=short(text(stmt.test)))
        elif isinstance(stmt, ast.Expr):
            self.expression(stmt.value, guards)
        # pass / break / continue / global / nonlocal / import carry no effect here


def _leaves(value, guards):
    """`a if c else b` -> (a, guards + c true), (b, guards + c false)."""
    if isinstance(value, ast.IfExp):
        condition = short(text(value.test))
        yield from _leaves(value.body, guards + (Guard(condition, "when_true"),))
        yield from _leaves(value.orelse, guards + (Guard(condition, "when_false"),))
    else:
        yield value, guards


def _value_text(value) -> str | None:
    """Canonical text of an assigned value.  A lambda is a definition with its
    own edit site, so only its parameters are part of the assigning effect."""
    if value is None:
        return None
    if isinstance(value, ast.Lambda):
        return f"lambda {text(value.args)}: <nested definition>"
    return short(text(value))


def extract(node) -> dict:
    """Effects of one function/lambda definition node."""
    if isinstance(node, ast.Lambda):
        collector = _Collector(None)
        collector.expression(node.body, ())
        for leaf, leaf_guards in _leaves(node.body, ()):
            collector.emit(leaf_guards, "return", value_shape=shape(leaf), value=short(text(leaf)))
        return {"effects": collector.effects, "conditions": collector.conditions,
                "dynamic": collector.dynamic, "self_name": None}
    params = node.args.posonlyargs + node.args.args
    self_name = params[0].arg if params else None
    collector = _Collector(self_name)
    for decorator in node.decorator_list:
        collector.expression(decorator, ())
    for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
        collector.expression(default, ())
    body = node.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]                                   # docstring
    collector.body(body, ())
    return {"effects": collector.effects, "conditions": collector.conditions,
            "dynamic": collector.dynamic, "self_name": self_name}


# --------------------------------------------------------------------------
# comparison and change conditions
# --------------------------------------------------------------------------

def _key(effect: dict) -> str:
    fields = {k: v for k, v in effect.items() if k not in {"owner", "owner_confidence"}}
    return json.dumps(fields, sort_keys=True)


def resolve_owner(effect: dict, self_name: str | None, site: dict) -> dict:
    """`self.x` inside a method of class C -> owner C.x (definite).
    Anything else (`clone.x`, `value.x`) -> owner unresolved (weak)."""
    if "attribute" not in effect:
        return effect
    out = dict(effect)
    placement = site.get("placement", {})
    if self_name and effect.get("base") == self_name and placement.get("container_kind") == "class" \
            and site.get("definition_role") in {"method", "property_getter", "property_setter",
                                                "classmethod"}:
        out["owner"] = placement["container"]
        out["owner_confidence"] = "definite"
    else:
        out["owner"] = None
        out["owner_confidence"] = "weak"
    return out


def compare(before: dict | None, after: dict | None) -> dict:
    a = before["effects"] if before else []
    b = after["effects"] if after else []
    keys_a = Counter(_key(e) for e in a)
    keys_b = Counter(_key(e) for e in b)
    added_keys = keys_b - keys_a
    removed_keys = keys_a - keys_b

    def pick(effects, wanted: Counter) -> list[dict]:
        wanted = Counter(wanted)
        out = []
        for effect in effects:
            key = _key(effect)
            if wanted[key] > 0:
                wanted[key] -= 1
                out.append(effect)
        return out

    conditions_a = before["conditions"] if before else set()
    conditions_b = after["conditions"] if after else set()
    return {
        "added": pick(b, added_keys),
        "removed": pick(a, removed_keys),
        "new_conditions": sorted(conditions_b - conditions_a),
        "removed_conditions": sorted(conditions_a - conditions_b),
        "total_before": len(a),
        "total_after": len(b),
    }


def _content(effect: dict) -> str:
    return json.dumps({k: v for k, v in effect.items()
                       if k not in {"guards", "owner", "owner_confidence"}}, sort_keys=True)


def kept_under_new_condition(diff: dict) -> list[tuple[dict, dict]]:
    """Pairs (removed, added) of the SAME effect whose patched version sits
    under extra, newly added conditions: `return attrs[1]` becoming
    `return attrs[1] if len(attrs) > 1 else {}`.  The old behaviour is kept
    whenever the new condition holds; only the other branch is new."""
    one_sided = set(diff["new_conditions"])
    pairs, used = [], set()
    for r in diff["removed"]:
        r_guards = [(g["condition"], g["sense"]) for g in r["guards"]]
        for index, a in enumerate(diff["added"]):
            if index in used or _content(a) != _content(r):
                continue
            a_guards = [(g["condition"], g["sense"]) for g in a["guards"]]
            extra = [g for g in a_guards if g not in r_guards]
            if all(g in a_guards for g in r_guards) and extra and \
                    all(c in one_sided for c, _ in extra):
                pairs.append((r, a))
                used.add(index)
                break
    return pairs


def classify(diff: dict, has_nested_sites: bool) -> tuple[str, str]:
    pairs = kept_under_new_condition(diff)
    kept_removed = {id(r) for r, _ in pairs}
    kept_added = {id(a) for _, a in pairs}
    added = [e for e in diff["added"] if id(e) not in kept_added]
    removed = [e for e in diff["removed"] if id(e) not in kept_removed]
    if pairs and not added and not removed:
        return "new_condition", (f"{len(pairs)} existing effect(s) now run only under a new "
                                 "condition; nothing else changed")
    if not added and not removed:
        if diff["new_conditions"] or diff["removed_conditions"]:
            return "existing_condition", "only branch conditions changed"
        if has_nested_sites:
            return "nested_only", "changes are inside nested definitions, reported separately"
        return "unconditional", ("the body changed in a way no effect captures; treated as "
                                 "unconditional (conservative)")
    one_sided = set(diff["new_conditions"]) | set(diff["removed_conditions"])
    changed = [(e, "added") for e in added] + [(e, "removed") for e in removed]
    unguarded = [e for e, _ in changed if not e["guards"]]
    if unguarded:
        return "unconditional", f"{len(unguarded)} changed effect(s) run under no condition"
    if all(any(g["condition"] in one_sided for g in e["guards"]) for e, _ in changed):
        note = (f"; {len(pairs)} existing effect(s) kept under the new condition" if pairs else "")
        return "new_condition", ("every changed effect sits under a condition the patch "
                                 "added or removed" + note)
    return "existing_condition", ("every changed effect sits under a condition, not all of "
                                  "them new")


def site_effects(footprint: dict, base: Sources, patched: Sources) -> tuple[list[dict], list[dict]]:
    """Per edited definition: change condition, effects added/removed.
    Returns (records, gaps)."""
    records, gaps = [], []
    sites = footprint["sites"]
    containers = {s["placement"]["container"] for s in sites if s["kind"] == "definition"}
    for site in sites:
        if site["kind"] == "file_scope":
            condition = ("module_level" if site["behavioural"] else
                         "artifact" if site.get("file_role") not in {None, "production_source"}
                         else "non_behavioural")
            records.append({"site": site["id"], "symbol": None, "file": site["file"],
                            "change_condition": condition,
                            "reason": f"file-level edit ({site.get('edit_nature') or 'statements'}"
                                      f": {', '.join(site.get('statement_kinds') or []) or 'n/a'})",
                            "new_conditions": [], "removed_conditions": [],
                            "effects_added": [], "effects_removed": []})
            continue
        base_record = {"site": site["id"], "symbol": site["qname"], "file": site["file"],
                       "new_conditions": [], "removed_conditions": [],
                       "effects_added": [], "effects_removed": []}
        if not site["behavioural"]:
            records.append({**base_record, "change_condition": "non_behavioural",
                            "reason": f"Stage 0: {site['change']}"})
            continue
        if site["definition_kind"] == "class":
            records.append({**base_record, "change_condition": "class_definition",
                            "reason": "class header or class-level settings changed "
                                      "(see contract changes); methods are separate sites"})
            continue
        before = after = None
        if site["change"] != "added":
            node, problem = base.node(site["before_span"], site["definition_kind"])
            if problem:
                gaps.append({"kind": "definition_not_located", "site": site["id"],
                             "side": "base", "reason": problem})
            before = extract(node) if node is not None else None
        if site["change"] != "removed":
            node, problem = patched.node(site["after_span"], site["definition_kind"])
            if problem:
                gaps.append({"kind": "definition_not_located", "site": site["id"],
                             "side": "patched", "reason": problem})
            after = extract(node) if node is not None else None
        for side, data in (("base", before), ("patched", after)):
            for call in (data or {}).get("dynamic", []):
                gaps.append({"kind": "dynamic_attribute_name", "site": site["id"], "side": side,
                             "reason": f"attribute name computed at runtime: {call}"})
        if (site["change"] != "added" and before is None) or \
                (site["change"] != "removed" and after is None):
            records.append({**base_record, "change_condition": "undetermined",
                            "reason": "definition could not be located in the source"})
            continue
        diff = compare(before, after)
        self_name = (after or before)["self_name"]
        added = [resolve_owner(e, self_name, site) for e in diff["added"]]
        removed = [resolve_owner(e, (before or after)["self_name"], site) for e in diff["removed"]]
        if site["change"] == "added":
            condition, reason = "new_definition", "definition added by the patch"
        elif site["change"] == "removed":
            condition, reason = "removed_definition", "definition removed by the patch"
        else:
            condition, reason = classify(diff, site["qname"] in containers)
        base_writes = sorted({(e.get("base"), e["attribute"]) for e in (before or {}).get("effects", [])
                              if e["kind"] in {"attribute_write", "attribute_mutate", "attribute_delete"}})
        records.append({**base_record, "change_condition": condition, "reason": reason,
                        "base_writes": [list(w) for w in base_writes],
                        "new_conditions": diff["new_conditions"],
                        "removed_conditions": diff["removed_conditions"],
                        "effects_added": added, "effects_removed": removed,
                        "effects_total": {"before": diff["total_before"],
                                          "after": diff["total_after"]}})
    records.sort(key=lambda r: (r["file"] or "", r["site"]))
    return records, gaps
