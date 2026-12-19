"""Stage B, Step 0: apply the candidate patch and collect static context.

Plain local checkout of the base commit from the bare clone in cache/repos
(no environment), separate copy with the patch applied. Scratch files (new
files at the repository root, as in experiments 1 and 2) are removed from the
patch first. For every edited Python file, Python's ast locates the innermost
enclosing function/method (or class / module statement) of each edited line in
the base and patched versions; their code is extracted with line numbers.
Non-Python files get a window of lines around each hunk. Source text is copied
verbatim. A patch that does not apply is recorded (apply_status), not judged.

    python experiment-3/stage_b/prepare_patch.py --batch 00
Writes outputs/stage_b/<id>/patch_static_context.json.
"""

from __future__ import annotations

import argparse
import ast
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from common_b import ROOT, b_dir, batch_ids, load_config, read_json, stage_a_dir, write_json

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def split_diff(text: str) -> list[dict]:
    sections, cur = [], None
    for line in text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
            cur = {"old": m.group(1), "new": m.group(2), "text": line, "is_new": False, "is_deleted": False}
            sections.append(cur)
            continue
        if cur is None:
            continue
        cur["text"] += line
        if line.startswith("new file mode") or line.startswith("--- /dev/null"):
            cur["is_new"] = True
        if line.startswith("deleted file mode") or line.startswith("+++ /dev/null"):
            cur["is_deleted"] = True
    return sections


def is_scratch(sec: dict) -> bool:
    return sec["is_new"] and "/" not in sec["new"]


def edited_lines(section_text: str) -> tuple[list[int], list[int]]:
    """(base-file lines removed or inserted next to, patched-file lines added or next to a removal)."""
    old_lines, new_lines, o, n = [], [], None, None
    for line in section_text.splitlines():
        m = HUNK.match(line)
        if m:
            o, n = int(m.group(1)), int(m.group(3))
            continue
        if o is None or line.startswith(("+++", "---", "\\")):
            continue
        if line.startswith("-"):
            old_lines.append(o)
            new_lines.append(max(n - 1, 1))   # removal sits after the previous patched line
            o += 1
        elif line.startswith("+"):
            new_lines.append(n)
            old_lines.append(max(o - 1, 1))   # insertion sits after the previous base line
            n += 1
        else:
            o += 1
            n += 1
    return sorted(set(old_lines)), sorted(set(new_lines))


def blocks(src: str, lines: list[int]) -> list[dict]:
    """For each line: the innermost enclosing function/method; otherwise the enclosing
    module- or class-level statement; a whole class only if nothing smaller encloses it."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []

    def start_of(n):
        return min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", [])])

    cands = []  # (symbol, start, end, class_header, kind, is_class)

    def visit(body, prefix, parent, class_header):
        for n in body:
            s, e = start_of(n), getattr(n, "end_lineno", n.lineno)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                cands.append((".".join(prefix + [n.name]), s, e, class_header, "function", False))
                visit(n.body, prefix + [n.name], "function", None)
            elif isinstance(n, ast.ClassDef):
                header = (n.lineno, max(n.lineno, n.body[0].lineno - 1))
                cands.append((".".join(prefix + [n.name]), s, e, class_header, "class", True))
                visit(n.body, prefix + [n.name], "class", header)
            elif parent in ("module", "class"):
                sym = ".".join(prefix + [f"<statement at line {s}>"])
                cands.append((sym, s, e, class_header, "statement", False))

    visit(tree.body, [], "module", None)
    found = {}
    for ln in lines:
        inside = [c for c in cands if c[1] <= ln <= c[2]]
        small = [c for c in inside if not c[5]] or inside
        if small:
            best = min(small, key=lambda c: c[2] - c[1])
        else:
            best = (f"<lines {max(1, ln - 2)}-{ln + 2}>", max(1, ln - 2), ln + 2, None, "lines", False)
        found[best[0]] = best
    return [{"symbol": k, "start": v[1], "end": v[2], "class_header": v[3], "kind": v[4]}
            for k, v in sorted(found.items(), key=lambda kv: kv[1][1])]


def numbered(src_lines: list[str], start: int, end: int, cap: int) -> str:
    end = min(end, len(src_lines))
    out = [f"{i}| {src_lines[i - 1]}" for i in range(max(1, start), end + 1)]
    if len(out) > cap:
        out = out[:cap] + [f"... [{len(out) - cap} more lines]"]
    return "\n".join(out)


def snippet(src: str, blk: dict, cap: int) -> dict:
    lines = src.splitlines()
    code = numbered(lines, blk["start"], blk["end"], cap)
    if blk["class_header"]:
        code = numbered(lines, *blk["class_header"], cap) + "\n...\n" + code
    return {"start_line": blk["start"], "end_line": blk["end"], "code": code}


def git(args, cwd=None, check=True):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, check=check)


def prepare(iid: str, cfg: dict, bare: Path | None = None) -> dict:
    inst = read_json(stage_a_dir(iid) / "instance.json")
    src = ROOT / cfg["patch_source"].format(instance_id=iid)
    if not src.exists():
        src = ROOT / cfg["patch_fallback"].format(instance_id=iid)
    raw = src.read_text(encoding="utf-8", errors="replace")
    sections = split_diff(raw)
    kept = [s for s in sections if not is_scratch(s)]
    diff = "".join(s["text"] for s in kept)
    bare = bare or ROOT / cfg["repos"].format(repo_slug=inst["repo"].replace("/", "__"))
    ba = cfg["behavior_analysis"]
    record = {"instance_id": iid, "patch_id": cfg["patch_id"], "base_commit": inst["base_commit"],
              "patch_source": str(src.relative_to(ROOT)) if src.is_relative_to(ROOT) else str(src),
              "scratch_files_removed": [s["new"] for s in sections if is_scratch(s)],
              "modified_files": [s["new"] if not s["is_deleted"] else s["old"] for s in kept],
              "diff": diff}
    tmp = Path(tempfile.mkdtemp(prefix="exp3_b_"))
    try:
        work = tmp / "repo"
        git(["clone", "-q", "--shared", "--no-checkout", str(bare), str(work)])
        git(["checkout", "-q", "--detach", inst["base_commit"]], cwd=work)
        (tmp / "candidate.diff").write_text(diff, encoding="utf-8")
        method, errors = None, []
        for flags in ([], ["--recount"]):  # --recount: hunk headers with wrong line counts
            chk = git(["apply", "--check", *flags, str(tmp / "candidate.diff")], cwd=work, check=False)
            if chk.returncode == 0:
                method = flags
                break
            errors.append(chk.stderr.strip()[-1000:])
        if method is None or not kept:
            record["apply_status"] = "failed" if kept else "empty_after_scratch_removal"
            record["apply_error"] = " | ".join(errors)
            return record
        record["apply_method"] = "git apply " + " ".join(method) if method else "git apply"
        before = {s["old"]: (work / s["old"]).read_text(encoding="utf-8", errors="replace")
                  for s in kept if not s["is_new"]}
        git(["apply", *method, str(tmp / "candidate.diff")], cwd=work)
        after = {s["new"]: (work / s["new"]).read_text(encoding="utf-8", errors="replace")
                 for s in kept if not s["is_deleted"]}
        record["apply_status"] = "applied"
        files, snippets, chars = [], [], 0
        for s in kept:
            old_ln, new_ln = edited_lines(s["text"])
            path = s["new"] if not s["is_deleted"] else s["old"]
            b_src, a_src = before.get(s["old"]) if not s["is_new"] else None, after.get(s["new"]) if not s["is_deleted"] else None
            files.append({"file": path,
                          "status": "added" if s["is_new"] else "deleted" if s["is_deleted"] else "modified",
                          "before_line_count": len(b_src.splitlines()) if b_src is not None else 0,
                          "after_line_count": len(a_src.splitlines()) if a_src is not None else 0})
            if path.endswith(".py") and ba["use_python_ast_when_available"]:
                b_blocks = {b["symbol"]: b for b in (blocks(b_src, old_ln) if b_src else [])}
                a_blocks = {b["symbol"]: b for b in (blocks(a_src, new_ln) if a_src else [])}
                for sym in dict.fromkeys(list(b_blocks) + list(a_blocks)):
                    bb, ab = b_blocks.get(sym), a_blocks.get(sym)
                    snippets.append({"file": path, "symbol": sym,
                                     "before": snippet(b_src, bb, ba["max_block_lines"]) if bb else None,
                                     "after": snippet(a_src, ab, ba["max_block_lines"]) if ab else None})
            else:
                w = ba["non_python_window"]
                snippets.append({"file": path, "symbol": "<hunks>",
                                 "before": {"code": "\n\n".join(numbered(b_src.splitlines(), l - w, l + w, ba["max_block_lines"])
                                                                for l in old_ln[:20])} if b_src else None,
                                 "after": {"code": "\n\n".join(numbered(a_src.splitlines(), l - w, l + w, ba["max_block_lines"])
                                                               for l in new_ln[:20])} if a_src else None})
        kept_snips = []
        for sn in snippets:
            size = len((sn["before"] or {}).get("code", "")) + len((sn["after"] or {}).get("code", ""))
            if chars + size > ba["max_code_context_chars"] and kept_snips:
                record.setdefault("context_truncated", []).append(f"{sn['file']}:{sn['symbol']}")
                continue
            chars += size
            kept_snips.append(sn)
        record["files"] = files
        record["changed_functions"] = [f"{s['file']}:{s['symbol']}" for s in snippets]
        record["before_after_snippets"] = kept_snips
        record["context_chars"] = chars
        return record
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    cfg = load_config("stage_b")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        rec = prepare(iid, cfg)
        write_json(b_dir(iid) / "patch_static_context.json", rec)
        print(f"{iid}: {rec['apply_status']} ({rec.get('apply_method', '-')}), files {len(rec['modified_files'])}, scratch removed "
              f"{len(rec['scratch_files_removed'])}, functions {len(rec.get('changed_functions', []))}, "
              f"context {rec.get('context_chars', 0)} chars"
              + (f", truncated {len(rec['context_truncated'])}" if rec.get("context_truncated") else ""))


if __name__ == "__main__":
    main()
