"""Build the annotator's input bundle for each instance.

The bundle holds ONLY what the annotator may see:
  - problem_statement   from cache/dataset/swe_bench_verified.jsonl (no hints)
  - candidate_diff      the OpenHands patch, with scratch files removed
  - base_context        base-commit code around every edit, by one fixed rule

Never included: gold patch, test results / category, SDSL output.

Context rule (same for every instance, CONTEXT_RULE below):
  For each line the candidate removes or inserts next to in an existing Python file,
  take the innermost enclosing function or method in the BASE file. Show it whole,
  preceded by its class header line(s) when it is a method. If the edit is not inside
  a function, show the enclosing top-level or class-level statement instead. New files
  have no base context (the diff shows them in full). Each block is capped at
  MAX_BLOCK_LINES lines, the whole context at MAX_TOTAL_LINES.

Scratch files = files the patch creates at the repository root (reproduce.py etc.).

    python experiment-1/ground_truth_labelling/build_inputs.py ID [ID ...]
    python experiment-1/ground_truth_labelling/build_inputs.py --batch 01
    python experiment-1/ground_truth_labelling/build_inputs.py --examples
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOGS = ROOT / "cache" / "20241029_OpenHands-CodeAct-2.1-sonnet-20241022" / "logs"
REPOS = ROOT / "cache" / "repos"
DATASET = ROOT / "cache" / "dataset" / "swe_bench_verified.jsonl"
BATCHES = HERE.parent / "exp_population" / "batches"
OUT = HERE / "inputs"

EXAMPLES = ["django__django-14434", "django__django-12663",
            "pydata__xarray-6461", "django__django-13406"]
MAX_BLOCK_LINES = 250
MAX_TOTAL_LINES = 1200
CONTEXT_RULE = ("innermost enclosing base-commit function/method of every edited line "
                "(with class header for methods); enclosing statement for edits outside "
                f"functions; no context for new files; caps {MAX_BLOCK_LINES}/block, "
                f"{MAX_TOTAL_LINES} total")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def split_diff(text: str) -> list[dict]:
    """Split a unified diff into per-file sections."""
    sections, current = [], None
    for line in text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
            current = {"old": m.group(1), "new": m.group(2), "text": line, "is_new": False,
                       "is_deleted": False}
            sections.append(current)
            continue
        if current is None:
            continue
        current["text"] += line
        if line.startswith("new file mode") or line.startswith("--- /dev/null"):
            current["is_new"] = True
        if line.startswith("deleted file mode") or line.startswith("+++ /dev/null"):
            current["is_deleted"] = True
    return sections


def edited_old_lines(section_text: str) -> list[int]:
    """Base-file line numbers the section removes, or inserts next to."""
    lines, old = [], None
    for line in section_text.splitlines():
        m = HUNK.match(line)
        if m:
            old = int(m.group(1))
            continue
        if old is None or line.startswith(("---", "+++")):
            continue
        if line.startswith("-"):
            lines.append(old)
            old += 1
        elif line.startswith("+"):
            lines.append(max(old - 1, 1))
        elif line.startswith("\\"):
            continue
        else:
            old += 1
    return sorted(set(lines))


def git_show(repo: str, commit: str, path: str) -> str | None:
    bare = REPOS / f"{repo}.git"
    r = subprocess.run(["git", f"--git-dir={bare}", "show", f"{commit}:{path}"],
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def enclosing_blocks(source: str, lines: list[int]) -> list[dict]:
    tree = ast.parse(source)
    src = source.splitlines()

    def start_of(node):
        decos = getattr(node, "decorator_list", [])
        return min([d.lineno for d in decos] + [node.lineno])

    blocks = {}
    for target in lines:
        chain = []  # outermost -> innermost nodes that contain target

        def visit(node, parents):
            for child in ast.iter_child_nodes(node):
                if hasattr(child, "lineno") and hasattr(child, "end_lineno") \
                        and start_of(child) <= target <= child.end_lineno:
                    chain.append((child, parents))
                    visit(child, parents + [child])
        visit(tree, [])
        funcs = [(n, p) for n, p in chain if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if funcs:
            node, parents = funcs[-1]
            kind = "method" if parents and isinstance(parents[-1], ast.ClassDef) else "function"
            headers = [src[c.lineno - 1].rstrip() for c in parents if isinstance(c, ast.ClassDef)]
            name = ".".join([c.name for c in parents if isinstance(c, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))] + [node.name])
        else:
            stmts = [(n, p) for n, p in chain if isinstance(n, ast.stmt) and not isinstance(n, ast.ClassDef)]
            if not stmts:
                continue
            node, parents = stmts[0] if not any(isinstance(x, ast.ClassDef) for x in stmts[0][1]) \
                else stmts[0]
            kind = "class-level statement" if parents else "module-level statement"
            headers = [src[c.lineno - 1].rstrip() for c in parents if isinstance(c, ast.ClassDef)]
            name = ".".join([c.name for c in parents if isinstance(c, ast.ClassDef)] + [type(node).__name__])
        start, end = start_of(node), node.end_lineno
        key = (start, end)
        if key not in blocks:
            body = src[start - 1:end]
            truncated = len(body) > MAX_BLOCK_LINES
            body = body[:MAX_BLOCK_LINES]
            blocks[key] = {"symbol": name, "kind": kind, "start_line": start, "end_line": end,
                           "class_headers": headers, "truncated": truncated,
                           "code": "\n".join(body)}
    return [blocks[k] for k in sorted(blocks)]


def build(iid: str, meta: dict) -> dict:
    d = meta[iid]
    repo, base = d["repo"].replace("/", "__"), d["base_commit"]
    patch = (LOGS / iid / "patch.diff").read_text(encoding="utf-8", errors="replace")
    kept, dropped, context, notes = [], [], [], []
    for sec in split_diff(patch):
        if sec["is_new"] and "/" not in sec["new"]:
            dropped.append(sec["new"])
            continue
        kept.append(sec["text"])
        if sec["is_new"]:
            continue
        path = sec["old"]
        if not path.endswith(".py"):
            notes.append(f"{path}: not Python, no base context")
            continue
        source = git_show(repo, base, path)
        if source is None:
            notes.append(f"{path}: not found at base commit")
            continue
        try:
            for block in enclosing_blocks(source, edited_old_lines(sec["text"])):
                context.append({"file": path, **block})
        except SyntaxError as exc:
            notes.append(f"{path}: base file does not parse ({exc})")
    total, capped = 0, []
    for block in context:
        n = block["code"].count("\n") + 1
        if total + n > MAX_TOTAL_LINES:
            notes.append(f"context cap reached; omitted {block['file']}:{block['symbol']}")
            continue
        total += n
        capped.append(block)
    return {"instance_id": iid, "repo": d["repo"], "base_commit": base,
            "problem_statement": d["problem_statement"],
            "candidate_diff": "".join(kept), "dropped_scratch_files": dropped,
            "base_context": capped, "context_rule": CONTEXT_RULE, "notes": notes}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("instance_id", nargs="*")
    parser.add_argument("--batch", help="e.g. 01")
    parser.add_argument("--examples", action="store_true")
    args = parser.parse_args()
    ids = list(args.instance_id)
    if args.batch:
        ids += [l.strip() for l in (BATCHES / f"batch_{args.batch}.txt").open() if l.strip()]
    if args.examples:
        ids += EXAMPLES
    if not ids:
        parser.error("give IDs, --batch or --examples")
    meta = {}
    for line in DATASET.open(encoding="utf-8"):
        rec = json.loads(line)
        meta[rec["instance_id"]] = rec
    OUT.mkdir(exist_ok=True)
    for iid in ids:
        bundle = build(iid, meta)
        (OUT / f"{iid}.json").write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        lines = sum(b["code"].count("\n") + 1 for b in bundle["base_context"])
        print(f"{iid:32} context blocks {len(bundle['base_context']):2}  lines {lines:4}  "
              f"dropped {bundle['dropped_scratch_files'] or '-'}  notes {len(bundle['notes'])}")
        for note in bundle["notes"]:
            print(f"    note: {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
