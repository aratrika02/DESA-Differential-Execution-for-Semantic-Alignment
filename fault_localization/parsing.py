"""Reading the searcher's JSON answers. Cheaper models often wrap JSON in markdown fences, add
text around it, or rename keys; this module accepts those forms and reports what it dropped."""

from __future__ import annotations

import json
import re
from typing import List, Optional, Tuple

from .scheduler import SearchAction
from .search_api import REQUIRED_ARGS, TOOL_SPECS, TOOL_NAMES

_ALLOWED_ARGS = {t["name"]: set(t["args"]) for t in TOOL_SPECS}


class ParseError(ValueError):
    pass


def extract_json(text: str) -> dict:
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    candidates = [t]
    if m:
        candidates.append(m.group(1).strip())
    start = t.find("{")
    if start >= 0:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            c = t[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    candidates.append(t[start:i + 1])
                    break
    last = None
    for c in candidates:
        try:
            obj = json.loads(c)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError as e:
            last = e
    raise ParseError(f"no JSON object found ({last})")


def _loc(d) -> Optional[dict]:
    if not isinstance(d, dict):
        return None
    fp = str(d.get("file_path") or d.get("file") or "").strip()
    if fp.startswith("/"):                       # OrcaLoca: '/repo__name/path' -> 'path'
        fp = fp[1:]
        fp = fp[fp.find("/") + 1:] if "/" in fp else fp
    cls = str(d.get("class_name") or d.get("class") or "").strip()
    meth = str(d.get("method_name") or d.get("method") or d.get("function_name") or "").strip()
    if not (fp or cls or meth):
        return None
    return {"file_path": fp, "class_name": cls, "method_name": meth}


def parse_actions(raw) -> Tuple[List[SearchAction], List[dict]]:
    actions, dropped = [], []
    for item in raw or []:
        if not isinstance(item, dict):
            dropped.append({"item": item, "why": "not an object"})
            continue
        name = item.get("action") or item.get("name") or item.get("tool")
        args = item.get("action_input")
        if args is None:
            args = item.get("args", item.get("arguments", item.get("input", {})))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = None
        if name not in TOOL_NAMES or not isinstance(args, dict):
            dropped.append({"item": item, "why": "unknown action or bad action_input"})
            continue
        unknown = set(args) - _ALLOWED_ARGS[name]
        clean = {k: v for k, v in args.items() if k in _ALLOWED_ARGS[name]
                 and v is not None and v != "" and str(v).lower() != "none"}
        if name == "search_file_tree" and "max_depth" in clean:
            try:
                clean["max_depth"] = int(clean["max_depth"])
            except (TypeError, ValueError):
                clean.pop("max_depth")
        missing = REQUIRED_ARGS[name] - set(clean)
        if missing:
            dropped.append({"item": item, "why": f"missing {sorted(missing)}"})
            continue
        for k in list(clean):
            if k != "max_depth":
                clean[k] = str(clean[k])
        if unknown:
            dropped.append({"item": item, "why": f"ignored unknown args {sorted(unknown)} (action kept)"})
        actions.append(SearchAction.make(name, clean))
    return actions, dropped


def parse_explore(text: str):
    obj = extract_json(text)
    obs = obj.get("observation_feedback", obj.get("observation"))
    if obs is None:
        raise ParseError("missing observation_feedback")
    pbs = [x for x in (_loc(d) for d in (obj.get("potential_bug_locations") or [])) if x]
    actions, dropped = parse_actions(obj.get("new_search_actions") or [])
    return str(obs), pbs, actions, dropped


def parse_conclusion(text: str) -> List[dict]:
    obj = extract_json(text)
    if "bug_locations" not in obj:
        raise ParseError("missing bug_locations")
    return [x for x in (_loc(d) for d in (obj.get("bug_locations") or [])) if x]
