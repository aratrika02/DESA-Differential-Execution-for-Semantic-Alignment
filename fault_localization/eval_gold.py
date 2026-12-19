"""Score fault-localization output against the gold patch (evaluation only).

The gold patch is read HERE ONLY; the agent never sees it. Standard library only.

Gold locations: every line the gold patch removes or changes, and the place where it inserts lines,
is mapped (in the base-commit file) to the enclosing entity:
  - a method (file::Class::method) or a top-level function (file::function); nested functions
    count as the function/method that holds them;
  - a line in a class body but outside any method -> the class (file::Class);
  - a module-level line -> the file only.
A file the patch creates gives a file-level gold location only. Test files are not in the
SWE-bench `patch` field (they are in `test_patch`, which is not read).

Metrics (OrcaLoca section 4.1.4, plus two common extras), per prediction list:
  file_match       all gold files are among the predicted files
  func_match       all gold functions/methods are among the predicted ones (n/a if gold has none)
  func_precision   share of predicted functions/methods that are gold (0 if none predicted)
  func_hit         at least one gold function/method predicted
  func_recall      share of gold functions/methods predicted
Prediction lists: `bug_locations` (the agent's conclusion), `top_k_from_context`, and their union.

  python -m fault_localization.eval_gold --ids django__django-14434 ...      # score runs
  python -m fault_localization.eval_gold --ids ... --gold-only               # just print gold locations
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


# ------------------------------------------------------------------ diff -> base lines
def changed_base_lines(patch: str) -> Dict[str, dict]:
    """{file: {"lines": set of base-file line numbers touched, "new_file": bool}}"""
    out: Dict[str, dict] = {}
    cur = None
    old_ln = 0
    in_header = True          # between 'diff --git' and the first hunk of a file
    src = ""
    pending_new = False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            cur = None
            in_header = True
            continue
        if in_header and line.startswith("--- "):
            src = line[4:].strip()
            pending_new = src == "/dev/null"
            continue
        if in_header and line.startswith("+++ "):
            dst = line[4:].strip()
            path = dst[2:] if dst.startswith("b/") else dst
            if path == "/dev/null":           # deleted file: use the old path
                path = src[2:] if src.startswith("a/") else src
            cur = out.setdefault(path, {"lines": set(), "new_file": pending_new})
            continue
        m = HUNK.match(line)
        if m:
            old_ln = int(m.group(1))
            in_header = False
            continue
        if in_header:
            continue
        if cur is None or not line:
            if cur is not None and not line:
                old_ln += 1                   # blank context line written without the leading space
            continue
        tag = line[0]
        if tag == " ":
            old_ln += 1
        elif tag == "-":
            cur["lines"].add(old_ln)
            old_ln += 1
        elif tag == "+":
            # insertion before old line `old_ln`: anchor on the line above (or the next one at the top)
            cur["lines"].add(max(old_ln - 1, 1))
        # '\ No newline at end of file' and others: ignore
    return out


# ------------------------------------------------------------------ base lines -> entities
def _scopes(tree: ast.AST) -> List[Tuple[int, int, str, str]]:
    """(start, end, kind, uid_suffix) for methods/top-level functions and classes."""
    res = []

    def visit(node, cls: Optional[str], in_func: bool):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, ast.ClassDef):
                if not in_func:
                    res.append((ch.lineno, ch.end_lineno, "class", ch.name))
                visit(ch, ch.name if not in_func else cls, in_func)
            elif isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not in_func:
                    suffix = f"{cls}::{ch.name}" if cls else ch.name
                    res.append((ch.lineno, ch.end_lineno, "method" if cls else "function", suffix))
                visit(ch, cls, True)          # nested defs collapse into this one
            else:
                visit(ch, cls, in_func)

    visit(tree, None, False)
    return res


def gold_locations(patch: str, base_repo: Path) -> dict:
    files: Set[str] = set()
    funcs: Set[str] = set()
    classes: Set[str] = set()
    module_level: Set[str] = set()
    for path, info in changed_base_lines(patch).items():
        files.add(path)
        if info["new_file"] or not path.endswith(".py"):
            continue
        fp = base_repo / path
        if not fp.is_file():
            continue
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        scopes = _scopes(tree)
        # decorator lines belong to their function/class
        deco = {}
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.decorator_list:
                deco[n.lineno] = min(d.lineno for d in n.decorator_list)
        scopes = [(deco.get(s, s), e, k, u) for s, e, k, u in scopes]
        for ln in info["lines"]:
            inner = [(s, e, k, u) for s, e, k, u in scopes if s <= ln <= e]
            fn = [x for x in inner if x[2] in ("method", "function")]
            if fn:
                funcs.add(f"{path}::{max(fn, key=lambda x: x[0])[3]}")
            elif inner:
                classes.add(f"{path}::{max(inner, key=lambda x: x[0])[3]}")
            else:
                module_level.add(path)
    return {"files": sorted(files), "functions": sorted(funcs), "classes": sorted(classes),
            "module_level_files": sorted(module_level)}


# ------------------------------------------------------------------ predictions
def pred_sets(locs: List[dict]) -> Tuple[Set[str], Set[str]]:
    files, funcs = set(), set()
    for l in locs or []:
        fp = (l.get("file_path") or "").strip()
        if not fp:
            continue
        files.add(fp)
        m, c = (l.get("method_name") or "").strip(), (l.get("class_name") or "").strip()
        if m:
            funcs.add(f"{fp}::{c}::{m}" if c else f"{fp}::{m}")
    return files, funcs


def score(gold: dict, locs: List[dict]) -> dict:
    gf, gfn = set(gold["files"]), set(gold["functions"])
    pf, pfn = pred_sets(locs)
    inter = gfn & pfn
    return {
        "n_pred_files": len(pf), "n_pred_funcs": len(pfn),
        "file_match": gf <= pf,
        "func_match": (gfn <= pfn) if gfn else None,
        "func_precision": round(len(inter) / len(pfn), 3) if pfn else 0.0,
        "func_hit": bool(inter) if gfn else None,
        "func_recall": round(len(inter) / len(gfn), 3) if gfn else None,
        "matched_funcs": sorted(inter),
    }


# ------------------------------------------------------------------ main
def load_patches(ids: List[str], dataset: Path) -> Dict[str, str]:
    want, out = set(ids), {}
    with open(dataset, encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row["instance_id"] in want:
                out[row["instance_id"]] = row["patch"]
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="fault_localization.eval_gold")
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--dataset", default="cache/dataset/swe_bench_verified.jsonl")
    ap.add_argument("--work", default="work")
    ap.add_argument("--runs", default="fault_loc_eval/runs", help="folder with <id>/localization.json")
    ap.add_argument("--out", default="fault_loc_eval/eval")
    ap.add_argument("--gold-only", action="store_true")
    a = ap.parse_args(argv)
    patches = load_patches(a.ids, ROOT / a.dataset)
    rows, details = [], {}
    for iid in a.ids:
        if iid not in patches:
            print(f"{iid}: not in dataset")
            continue
        gold = gold_locations(patches[iid], ROOT / a.work / iid / "base")
        if a.gold_only:
            print(json.dumps({iid: gold}, indent=2))
            continue
        run = ROOT / a.runs / iid / "localization.json"
        if not run.exists():
            print(f"{iid}: no run at {run}")
            continue
        res = json.loads(run.read_text(encoding="utf-8"))
        concl = res.get("bug_locations") or []
        topk = res.get("top_k_from_context") or []
        d = {"gold": gold, "stop_reason": res.get("stop_reason"),
             "bug_locations_source": res.get("bug_locations_source")}
        for name, locs in (("conclusion", concl), ("top_k_context", topk), ("union", concl + topk)):
            s = score(gold, locs)
            d[name] = s
            rows.append({"instance_id": iid, "prediction": name, **{k: v for k, v in s.items() if k != "matched_funcs"},
                         "n_gold_funcs": len(gold["functions"]), "n_gold_files": len(gold["files"])})
        details[iid] = d
    if a.gold_only or not rows:
        return
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "eval_details.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    with open(out / "eval.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{'instance':32} {'pred':14} file_m func_m prec  hit   recall")
    for r in rows:
        print(f"{r['instance_id']:32} {r['prediction']:14} {str(r['file_match']):6} {str(r['func_match']):6} "
              f"{r['func_precision']:<5} {str(r['func_hit']):5} {r['func_recall']}")
    for name in ("conclusion", "top_k_context", "union"):
        sub = [r for r in rows if r["prediction"] == name]
        fm = [r["func_match"] for r in sub if r["func_match"] is not None]
        print(f"{name:14} n={len(sub)}  file match {sum(r['file_match'] for r in sub)}/{len(sub)}  "
              f"func match {sum(fm)}/{len(fm)}  mean func precision "
              f"{sum(r['func_precision'] for r in sub) / len(sub):.2f}")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
