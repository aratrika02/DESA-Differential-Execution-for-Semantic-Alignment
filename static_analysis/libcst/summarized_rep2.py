#!/usr/bin/env python3
"""Show patch-affected LibCST nodes as before/after source.

The script is read-only. It obtains each patch, identifies the exact added and
removed lines inside its unified-diff hunks, parses the base and patched files
with LibCST, and prints only meaningful CST nodes overlapping those lines.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import libcst as cst
from libcst.metadata import MetadataWrapper, PositionProvider


HUNK_HEADER = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@"
)


@dataclass
class FileChange:
    old_path: str | None
    new_path: str | None
    old_lines: set[int] = field(default_factory=set)
    new_lines: set[int] = field(default_factory=set)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or "<unknown>"


@dataclass(frozen=True)
class NodeRecord:
    kind: str
    start: int
    end: int
    depth: int
    code: str
    priority: int

    def contains(self, other: "NodeRecord") -> bool:
        """Does this node's line range strictly enclose the other's?"""
        if self is other:
            return False
        if (self.start, self.end) == (other.start, other.end):
            # Same span, e.g. `If` and the `Assign` on its single line.
            # The shallower node wins; ties broken deterministically.
            return (self.depth, self.kind) < (other.depth, other.kind)
        return self.start <= other.start and other.end <= self.end


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance_id", help="instance directory name under the work directory")
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(),
        help="SDSL root directory (default: current directory)",
    )
    parser.add_argument(
        "--work-dir", type=Path, default=Path("work"),
        help="work directory, absolute or relative to --root (default: work)",
    )
    parser.add_argument(
        "--cache-dir", type=Path, default=Path("cache"),
        help="cache directory, absolute or relative to --root (default: cache)",
    )
    parser.add_argument(
        "--arms", nargs="+", default=["gold", "candidate"],
        help="patched arms to compare with base (default: gold candidate)",
    )
    parser.add_argument(
        "--file", action="append", dest="files",
        help="repo-relative file to inspect; repeat for multiple files. "
        "Default: every Python file in the selected patches",
    )
    parser.add_argument(
        "--max-lines", type=int, default=14,
        help="maximum displayed lines for one CST node; 0 means unlimited. "
        "A truncated node still shows its head and its closing line",
    )
    parser.add_argument(
        "--nested", action="store_true",
        help="also print nodes enclosed by another selected node. Off by "
        "default: an if/elif chain is an If inside an else, so every chain "
        "would otherwise be reported once per level",
    )
    return parser.parse_args()


def resolve_from_root(path: Path, root: Path) -> Path:
    return path if path.is_absolute() else root / path


def load_manifest(root: Path, work_dir: Path, instance_id: str) -> dict:
    path = resolve_from_root(work_dir, root) / instance_id / "input_manifest.json"
    if not path.is_file():
        raise FileNotFoundError(f"manifest not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def arm_root(root: Path, manifest: dict, arm: str) -> Path:
    path = Path(manifest["arms"][arm]["path"])
    return resolve_from_root(path, root)


def decode_diff_path(raw: str) -> str | None:
    value = raw.strip()
    if value == "/dev/null":
        return None
    if value.startswith('"'):
        try:
            value = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            pass
    else:
        value = value.split("\t", 1)[0]
    if value.startswith(("a/", "b/")):
        value = value[2:]
    return value


def parse_patch(text: str) -> list[FileChange]:
    """Parse exact changed line numbers from unified-diff hunk bodies."""
    lines = text.splitlines()
    changes: list[FileChange] = []
    current: FileChange | None = None
    pending_old: str | None = None
    index = 0

    while index < len(lines):
        line = lines[index]
        if line.startswith("--- "):
            pending_old = decode_diff_path(line[4:])
            index += 1
            continue
        if line.startswith("+++ "):
            current = FileChange(pending_old, decode_diff_path(line[4:]))
            changes.append(current)
            index += 1
            continue

        match = HUNK_HEADER.match(line)
        if match and current is not None:
            old_line = int(match.group(1))
            new_line = int(match.group(3))
            index += 1
            while index < len(lines):
                body = lines[index]
                if HUNK_HEADER.match(body) or body.startswith("diff --git "):
                    break
                if (body.startswith("--- ") and index + 1 < len(lines)
                        and lines[index + 1].startswith("+++ ")):
                    break
                if body.startswith("\\ No newline at end of file"):
                    index += 1
                    continue
                if not body:
                    index += 1
                    continue
                marker = body[0]
                if marker == " ":
                    old_line += 1
                    new_line += 1
                elif marker == "-":
                    current.old_lines.add(old_line)
                    old_line += 1
                elif marker == "+":
                    current.new_lines.add(new_line)
                    new_line += 1
                index += 1
            continue
        index += 1

    merged: dict[tuple[str | None, str | None], FileChange] = {}
    for change in changes:
        key = (change.old_path, change.new_path)
        target = merged.setdefault(key, FileChange(*key))
        target.old_lines.update(change.old_lines)
        target.new_lines.update(change.new_lines)
    return sorted(merged.values(), key=lambda change: change.path)


def load_gold_patch(cache: Path, instance_id: str) -> str | None:
    dataset = cache / "dataset" / "swe_bench_verified.jsonl"
    if not dataset.is_file():
        return None
    with dataset.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("instance_id") == instance_id:
                return row.get("patch")
    return None


def load_candidate_patch(cache: Path, manifest: dict, instance_id: str) -> str | None:
    submission = manifest.get("submission")
    if not submission:
        return None
    path = cache / submission / "logs" / instance_id / "patch.diff"
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def fallback_changes(root: Path, manifest: dict, arm: str) -> list[FileChange]:
    """Derive exact ranges in memory if the original patch cannot be loaded."""
    base = arm_root(root, manifest, "base")
    patched = arm_root(root, manifest, arm)
    output: list[FileChange] = []
    for relative in manifest["arms"][arm].get("files_changed", []):
        before_path = base / relative
        after_path = patched / relative
        before = (before_path.read_text(encoding="utf-8", errors="replace").splitlines()
                  if before_path.is_file() else [])
        after = (after_path.read_text(encoding="utf-8", errors="replace").splitlines()
                 if after_path.is_file() else [])
        change = FileChange(relative if before_path.is_file() else None,
                            relative if after_path.is_file() else None)
        matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
        for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
            if tag != "equal":
                change.old_lines.update(range(old_start + 1, old_end + 1))
                change.new_lines.update(range(new_start + 1, new_end + 1))
        output.append(change)
    return output


def patch_changes(root: Path, cache: Path, manifest: dict,
                  instance_id: str, arm: str) -> tuple[list[FileChange], str]:
    patch = (load_gold_patch(cache, instance_id) if arm == "gold"
             else load_candidate_patch(cache, manifest, instance_id)
             if arm == "candidate" else None)
    if patch:
        parsed = parse_patch(patch)
        if parsed:
            return parsed, "stored patch"
    return fallback_changes(root, manifest, arm), "in-memory base/arm diff fallback"


def overlaps(start: int, end: int, changed: set[int]) -> bool:
    return any(start <= line <= end for line in changed)


def node_priority(node: cst.CSTNode, start_line: int,
                  changed_lines: set[int]) -> int | None:
    if isinstance(node, cst.Lambda):
        return 0
    if isinstance(node, cst.IfExp):
        return 1
    if isinstance(node, (
        cst.Assign, cst.AnnAssign, cst.AugAssign, cst.Return, cst.Raise,
        cst.Assert, cst.Import, cst.ImportFrom, cst.Expr, cst.Del,
        cst.Global, cst.Nonlocal, cst.Pass, cst.Break, cst.Continue,
    )):
        return 2
    if isinstance(node, (cst.If, cst.While, cst.For, cst.With, cst.Try)):
        return 3
    # A function/class is useful when its declaration itself changed or the
    # whole definition was added. Do not select a 100-line function merely
    # because a removed blank line inside its body has no smaller CST node.
    if isinstance(node, (cst.FunctionDef, cst.ClassDef)) and start_line in changed_lines:
        return 4
    return None


def control_description(module: cst.Module, node: cst.CSTNode) -> str | None:
    if isinstance(node, cst.IfExp):
        return "IfExp condition: " + module.code_for_node(node.test).strip()
    if isinstance(node, cst.If):
        return "If condition: " + module.code_for_node(node.test).strip()
    if isinstance(node, cst.While):
        return "While condition: " + module.code_for_node(node.test).strip()
    if isinstance(node, cst.For):
        return "For iterator: " + module.code_for_node(node.iter).strip()
    return None


class ChangedNodeCollector(cst.CSTVisitor):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, module: cst.Module, changed_lines: set[int]) -> None:
        self.module = module
        self.changed_lines = changed_lines
        self.depth = 0
        self.nodes: list[NodeRecord] = []
        self.controls: list[str] = []

    def on_visit(self, node: cst.CSTNode) -> bool:
        self.depth += 1
        try:
            position = self.get_metadata(PositionProvider, node)
        except KeyError:
            return True
        if not overlaps(position.start.line, position.end.line, self.changed_lines):
            return True
        priority = node_priority(node, position.start.line, self.changed_lines)
        if priority is not None:
            self.nodes.append(NodeRecord(
                kind=type(node).__name__, start=position.start.line,
                end=position.end.line, depth=self.depth,
                code=self.module.code_for_node(node).strip(), priority=priority,
            ))
        control = control_description(self.module, node)
        if control:
            self.controls.append(control)
        return True

    def on_leave(self, original_node: cst.CSTNode) -> None:
        self.depth -= 1


def drop_enclosed(nodes: list[NodeRecord]) -> list[NodeRecord]:
    """Keep only nodes that no other selected node encloses.

    Without this, one if/elif/else chain is reported once per level plus once
    per statement inside it -- an `elif` is an `If` nested in an `else`, so the
    nesting multiplies. On django__django-13406 the candidate produced roughly
    thirty-five entries for about six real constructs.

    The enclosing node is the one kept: it is the construct the patch changed,
    and its body is shown with it.
    """
    return [node for node in nodes
            if not any(other.contains(node) for other in nodes)]


def smallest_nodes(nodes: list[NodeRecord], changed_lines: set[int],
                   nested: bool = False) -> list[NodeRecord]:
    selected: dict[tuple[str, int, int, str], NodeRecord] = {}
    for line in sorted(changed_lines):
        candidates = [node for node in nodes if node.start <= line <= node.end]
        if not candidates:
            continue
        best = min(candidates, key=lambda node: (
            node.priority, node.end - node.start, -node.depth,
            node.kind, node.code,
        ))
        selected[(best.kind, best.start, best.end, best.code)] = best
    chosen = list(selected.values())
    if not nested:
        chosen = drop_enclosed(chosen)
    return sorted(chosen, key=lambda node: (node.start, node.end, node.kind))


def parse_side(path: Path | None, changed_lines: set[int],
               nested: bool = False) -> tuple[list[str], list[NodeRecord], list[str]]:
    if path is None or not path.is_file():
        return [], [], []
    text = path.read_text(encoding="utf-8", errors="replace")
    source_lines = text.splitlines()
    module = cst.parse_module(text)
    wrapper = MetadataWrapper(module)
    collector = ChangedNodeCollector(wrapper.module, changed_lines)
    wrapper.visit(collector)
    return source_lines, smallest_nodes(collector.nodes, changed_lines, nested), collector.controls


def show_changed_lines(label: str, lines: list[str], changed: set[int]) -> None:
    print(f"\n{label} changed lines:")
    if not changed:
        print("  (none; this side of the hunk is an insertion or deletion)")
        return
    for number in sorted(changed):
        text = lines[number - 1] if 1 <= number <= len(lines) else ""
        print(f"  {number:>6}: {text}")


def truncate_lines(code: str, maximum: int) -> list[str]:
    """Shorten by LINES, keeping the head and the closing line.

    Character truncation cut mid-token: on django__django-13406 an
    `elif value.values_query_type == 'values_list'` became `elif value...`,
    losing the condition, which is the part worth reading. Keeping whole lines
    and the final line preserves both the construct's opening and its shape.
    """
    lines = code.splitlines() or [""]
    if maximum <= 0 or len(lines) <= maximum:
        return lines
    head = maximum - 2
    omitted = len(lines) - head - 1
    return [*lines[:head], f"... {omitted} line(s) omitted ...", lines[-1]]


def show_nodes(label: str, nodes: list[NodeRecord], maximum: int,
               changed: set[int]) -> None:
    print(f"\n{label} smallest meaningful CST nodes:")
    if not nodes:
        if not changed:
            # The line section already said this side is an insertion or a
            # deletion; do not blame whitespace for it.
            print("  (none; this side of the hunk is an insertion or deletion)")
        else:
            print("  (none; the changed material may be whitespace or comments only)")
        return
    for node in nodes:
        print(f"  [{node.start}-{node.end}] {node.kind}")
        for line in truncate_lines(node.code, maximum):
            print(f"      {line}")


def show_control_delta(before: list[str], after: list[str]) -> None:
    """Always printed, with an explicit `(none)`.

    Emitting the section only when it has content lets a reader infer which
    arm is which from its presence, which defeats blind comparison.
    """
    removed = list((Counter(before) - Counter(after)).elements())
    added = list((Counter(after) - Counter(before)).elements())
    print("\nControl-flow CST changes:")
    if not removed and not added:
        print("  (none; this patch added or removed no branching construct)")
        return
    for item in sorted(removed):
        print(f"  - {item}")
    for item in sorted(added):
        print(f"  + {item}")


def main() -> int:
    args = arguments()
    if args.max_lines < 0:
        print("ERROR: --max-lines must be zero or greater", file=sys.stderr)
        return 2
    root = args.root.expanduser().resolve()
    cache = resolve_from_root(args.cache_dir, root)
    try:
        manifest = load_manifest(root, args.work_dir, args.instance_id)
    except (FileNotFoundError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    available = manifest.get("arms", {})
    invalid = [arm for arm in args.arms if arm == "base" or arm not in available]
    if "base" not in available or invalid:
        print(f"ERROR: invalid patched arm(s): {', '.join(invalid)}", file=sys.stderr)
        return 2

    selected_files = set(args.files or [])
    failures = 0
    for arm in args.arms:
        changes, source = patch_changes(root, cache, manifest, args.instance_id, arm)
        if selected_files:
            changes = [change for change in changes
                       if change.old_path in selected_files or change.new_path in selected_files]
        print("\n" + "#" * 88)
        print(f"INSTANCE: {args.instance_id}")
        print(f"ARM:      {arm} versus base")
        print(f"RANGES:   {source}")
        print("#" * 88)
        if not changes:
            print("No matching changed files.")
            continue

        for change in changes:
            if Path(change.path).suffix != ".py":
                print(f"\nSkipping non-Python file: {change.path}")
                continue
            base_path = (arm_root(root, manifest, "base") / change.old_path
                         if change.old_path else None)
            patched_path = (arm_root(root, manifest, arm) / change.new_path
                            if change.new_path else None)
            print("\n" + "=" * 88)
            print(f"FILE: {change.path}")
            print("=" * 88)
            try:
                before_lines, before_nodes, before_controls = parse_side(
                    base_path, change.old_lines, args.nested)
                after_lines, after_nodes, after_controls = parse_side(
                    patched_path, change.new_lines, args.nested)
            except cst.ParserSyntaxError as error:
                failures += 1
                print(f"LibCST parse failure: {error}")
                continue
            show_changed_lines("BEFORE", before_lines, change.old_lines)
            show_changed_lines("AFTER", after_lines, change.new_lines)
            show_nodes("BEFORE", before_nodes, args.max_lines, change.old_lines)
            show_nodes("AFTER", after_nodes, args.max_lines, change.new_lines)
            show_control_delta(before_controls, after_controls)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())