"""No-LLM localization baseline: code-like names from the issue text, looked up in the CodeGraph.

For each instance, writes outputs/fault_localization/<id>/baseline.json with the same location format
as the agent (file_path, class_name, method_name), plus which name produced which match.

Names taken from the issue (problem_statement only):
  - traceback frames  File ".../path.py", line N, in func   -> that function in that file
  - text in backticks, and words that look like code: contain '_' or '.', CamelCase, or written
    as a call  name(  ; dotted names (QuerySet.filter, xr.where) are split into their parts
  - Python keywords/builtins and names shorter than 3 characters are dropped
Lookup (exact names only, every match is kept):
  - Class.method with that class and method in the graph -> that method
  - otherwise each name -> every function, method or class with that name; a name ending in .py -> files
Ranking (fixed rule, no LLM), used for the top-k list:
  traceback frame in the repo  3 + position (frames lower in the traceback, i.e. closer to the error,
                               rank higher)
  Class.method match           2
  plain name match             1 / (number of definitions with that name)  -> rare names rank higher
  a location reached by several names keeps its best score; ties broken alphabetically.
Writes both lists: `bug_locations` (top k, default 5) and `all_matches` (every match).
The same issue always gives the same output.

  python -m fault_localization.baseline --ids django__django-14434 ...
"""

from __future__ import annotations

import argparse
import builtins
import json
import keyword
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple

import yaml

from .codegraph import CodeGraph

ROOT = Path(__file__).resolve().parent.parent
PKG = Path(__file__).resolve().parent

_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
_DOTTED = re.compile(rf"{_IDENT}(?:\.{_IDENT})*")
_BACKTICK = re.compile(r"`([^`\n]+)`")
_TRACE = re.compile(r'File "([^"]+\.py)", line \d+, in (' + _IDENT + r")")
_SKIP = set(keyword.kwlist) | set(dir(builtins)) | {"self", "cls", "args", "kwargs", "None", "True", "False"}


def _codeish(tok: str, text: str, end: int) -> bool:
    if "_" in tok or "." in tok:
        return True
    if re.search(r"[a-z][A-Z]|^[A-Z][a-z0-9]+[A-Z]", tok):     # CamelCase / camelCase
        return True
    return text[end:end + 1] == "("                           # written as a call


def extract_names(issue: str) -> Dict[str, List[Tuple[str, ...]]]:
    """{"traceback": [(path, func)], "dotted": [(A, b)], "names": [(name,)]}"""
    trace = list(dict.fromkeys((m.group(1), m.group(2)) for m in _TRACE.finditer(issue)))  # keep order
    tokens: Set[str] = set()
    for m in _BACKTICK.finditer(issue):
        tokens.update(_DOTTED.findall(m.group(1)))
    for m in _DOTTED.finditer(issue):
        tok = m.group(0)
        if _codeish(tok, issue, m.end()):
            tokens.add(tok)
    dotted, names = set(), set()
    for tok in tokens:
        parts = [p for p in tok.split(".") if p]
        if tok.endswith(".py") or (len(parts) >= 2 and parts[-1] == "py"):
            names.add((parts[-2] + ".py",) if len(parts) >= 2 else (tok,))
            continue
        for a, b in zip(parts, parts[1:]):
            dotted.add((a, b))
        for p in parts:
            if len(p) >= 3 and p not in _SKIP:
                names.add((p,))
    return {"traceback": trace, "dotted": sorted(dotted), "names": sorted(names)}


def _loc(uid: str, kg: CodeGraph) -> dict:
    parts = uid.split("::")
    t = kg.ntype(uid)
    if t == "method":
        return {"file_path": parts[0], "class_name": parts[-2], "method_name": parts[-1]}
    if t == "class":
        return {"file_path": parts[0], "class_name": parts[-1], "method_name": ""}
    if t == "function":
        return {"file_path": parts[0], "class_name": "", "method_name": parts[-1]}
    return {"file_path": parts[0], "class_name": "", "method_name": ""}


def lookup(found: dict, kg: CodeGraph) -> Tuple[List[dict], List[dict]]:
    """All matches, ranked best first (see module docstring)."""
    uids: Dict[str, Tuple[float, str]] = {}      # uid -> (best score, the name that gave it)
    log: List[dict] = []

    def add(uid: str, score: float, src: str):
        if uid not in uids or score > uids[uid][0]:
            uids[uid] = (score, src)
    files = [n for n in kg.graph if kg.ntype(n) == "file"]
    n_tb = max(len(found["traceback"]), 1)
    for pos, (path, func) in enumerate(found["traceback"]):
        cands = [f for f in files if path.replace("\\", "/").endswith("/" + f) or path == f]
        hits = []
        for f in sorted(cands, key=len, reverse=True)[:1]:   # longest matching repo path
            for iv in kg.all_definitions(func):
                if iv.file_path == f and iv.type in ("function", "method"):
                    hits.append(f"{f}::{iv.class_name}::{func}" if iv.class_name else f"{f}::{func}")
        for h in hits:
            add(h, 3 + pos / n_tb, f"traceback {path}:{func}")
        log.append({"name": f"{path}:{func}", "kind": "traceback", "matches": len(hits)})
    for a, b in found["dotted"]:
        hits = [f"{iv.file_path}::{a}::{b}" for iv in kg.all_definitions(b)
                if iv.type == "method" and iv.class_name == a]
        for h in hits:
            add(h, 2, f"{a}.{b}")
        if hits:
            log.append({"name": f"{a}.{b}", "kind": "dotted", "matches": len(hits)})
    for (n,) in found["names"]:
        hits = []
        for iv in kg.all_definitions(n):
            if iv.type == "file":
                hits.append(iv.file_path)
            elif iv.type in ("function", "class"):
                hits.append(f"{iv.file_path}::{n}")
            elif iv.type == "method":
                hits.append(f"{iv.file_path}::{iv.class_name}::{n}")
        hits = [h for h in hits if kg.exists(h)]
        for h in hits:
            add(h, 1 / len(hits), n)
        log.append({"name": n, "kind": "name", "matches": len(hits)})
    ranked = sorted(uids.items(), key=lambda kv: (-kv[1][0], kv[0]))
    locs = [{**_loc(u, kg), "score": round(sc, 3), "from": src} for u, (sc, src) in ranked]
    return locs, log


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="fault_localization.baseline")
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--config")
    ap.add_argument("--out", default="fault_loc_eval/runs")
    ap.add_argument("--top-k", type=int, default=5)
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(Path(a.config or PKG / "config" / "default.yaml").read_text(encoding="utf-8"))
    issues = {}
    with open(ROOT / cfg["paths"]["dataset"], encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row["instance_id"] in a.ids:
                issues[row["instance_id"]] = row["problem_statement"]
    for iid in a.ids:
        repo = ROOT / cfg["paths"]["work"] / iid / "base"
        kg = CodeGraph(str(repo), cfg["exclude"])
        found = extract_names(issues[iid])
        locs, log = lookup(found, kg)
        out = ROOT / a.out / iid
        out.mkdir(parents=True, exist_ok=True)
        (out / "baseline.json").write_text(json.dumps(
            {"instance_id": iid, "top_k": a.top_k, "bug_locations": locs[: a.top_k], "all_matches": locs,
             "names": found, "lookup": log}, indent=2), encoding="utf-8")
        n_f = sum(1 for l in locs if l["method_name"])
        print(f"{iid}: {len(found['names'])} names, {len(found['traceback'])} traceback frames -> "
              f"{len(locs)} matches ({n_f} functions/methods); top {a.top_k} kept")


if __name__ == "__main__":
    main()
