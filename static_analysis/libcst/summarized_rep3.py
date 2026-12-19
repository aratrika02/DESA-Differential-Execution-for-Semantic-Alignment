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
        return (
            self.start <= other.start
            and self.end >= other.end
            and (self.start, self.end) != (other.start, other.end)
        )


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
        "--max-code", type=int, default=500,
        help="maximum displayed characters for one CST node; 0 means unlimited "
        "(default: 500; excerpts preserve both the beginning and end)",
    )
    parser.add_argument(
        "--max-lines", type=int, default=14,
        help="maximum displayed lines for one CST node; 0 means unlimited "
        "(default: 14)",
    )
    parser.add_argument(
        "--nested", action="store_true",
        help="show the legacy per-line node selection, including nested nodes",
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
    def one_line(value: cst.CSTNode) -> str:
        code = module.code_for_node(value).replace("\\\n", " ")
        return " ".join(code.split())

    if isinstance(node, cst.IfExp):
        return "IfExp condition: " + one_line(node.test)
    if isinstance(node, cst.If):
        return "If condition: " + one_line(node.test)
    if isinstance(node, cst.While):
        return "While condition: " + one_line(node.test)
    if isinstance(node, cst.For):
        return "For iterator: " + one_line(node.iter)
    if isinstance(node, cst.BooleanOperation):
        operator = "and" if isinstance(node.operator, cst.And) else "or"
        return f"BooleanOperation ({operator}): " + one_line(node)
    return None


class ChangedNodeCollector(cst.CSTVisitor):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, module: cst.Module, changed_lines: set[int]) -> None:
        self.module = module
        self.changed_lines = changed_lines
        self.depth = 0
        self.parents: list[cst.CSTNode] = []
        self.nodes: list[NodeRecord] = []
        self.controls: list[str] = []

    def on_visit(self, node: cst.CSTNode) -> bool:
        self.depth += 1
        parent = self.parents[-1] if self.parents else None
        self.parents.append(node)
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
        if isinstance(node, cst.BooleanOperation) and isinstance(
            parent, (cst.If, cst.IfExp, cst.While)
        ) and parent.test is node:
            # The enclosing condition already reports this exact expression.
            control = None
        if control:
            self.controls.append(control)
        return True

    def on_leave(self, original_node: cst.CSTNode) -> None:
        self.parents.pop()
        self.depth -= 1


def legacy_smallest_nodes(
    nodes: list[NodeRecord], changed_lines: set[int]
) -> list[NodeRecord]:
    """Select one smallest node per changed line (the original behaviour)."""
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
    return sorted(selected.values(), key=lambda node: (node.start, node.end, node.kind))


def contiguous_groups(lines: set[int]) -> list[set[int]]:
    groups: list[set[int]] = []
    for line in sorted(lines):
        if not groups or line != max(groups[-1]) + 1:
            groups.append({line})
        else:
            groups[-1].add(line)
    return groups


def is_code_line(source_lines: list[str], number: int) -> bool:
    if not 1 <= number <= len(source_lines):
        return False
    stripped = source_lines[number - 1].strip()
    return bool(stripped) and not stripped.startswith("#")


def concise_nodes(
    nodes: list[NodeRecord], changed_lines: set[int], source_lines: list[str]
) -> list[NodeRecord]:
    """Cover each changed region without also printing its nested children."""
    selected: dict[tuple[str, int, int, str], NodeRecord] = {}

    for group in contiguous_groups(changed_lines):
        # Comments and blank lines remain visible in the changed-line section,
        # but should not make a large enclosing statement beat the expression
        # that actually changed.
        remaining = {line for line in group if is_code_line(source_lines, line)}
        while remaining:
            candidates = [
                node for node in nodes
                if any(node.start <= line <= node.end for line in remaining)
            ]
            if not candidates:
                break

            def rank(node: NodeRecord) -> tuple[int, int, int, int, str, str]:
                covered = sum(node.start <= line <= node.end for line in remaining)
                return (
                    -covered,
                    node.end - node.start,
                    node.priority,
                    -node.depth,
                    node.kind,
                    node.code,
                )

            best = min(candidates, key=rank)
            selected[(best.kind, best.start, best.end, best.code)] = best
            remaining = {
                line for line in remaining
                if not best.start <= line <= best.end
            }

    ordered = sorted(
        selected.values(), key=lambda node: (node.start, -node.end, node.kind)
    )
    # A node selected for one changed region may enclose a node selected for a
    # second region. Keep the enclosing construct once instead of printing the
    # same construct again through its descendants.
    return [
        node for node in ordered
        if not any(other.contains(node) for other in ordered)
    ]


def parse_side(
    path: Path | None, changed_lines: set[int], include_nested: bool
) -> tuple[list[str], list[NodeRecord], list[str]]:
    if path is None or not path.is_file():
        return [], [], []
    text = path.read_text(encoding="utf-8", errors="replace")
    source_lines = text.splitlines()
    module = cst.parse_module(text)
    wrapper = MetadataWrapper(module)
    collector = ChangedNodeCollector(wrapper.module, changed_lines)
    wrapper.visit(collector)
    selected = (
        legacy_smallest_nodes(collector.nodes, changed_lines)
        if include_nested
        else concise_nodes(collector.nodes, changed_lines, source_lines)
    )
    return source_lines, selected, collector.controls


def empty_side_message(label: str) -> str:
    if label == "BEFORE":
        return "(none; this is an insertion, so there are no before lines)"
    return "(none; this is a deletion, so there are no after lines)"


def show_changed_lines(label: str, lines: list[str], changed: set[int]) -> None:
    print(f"\n{label} changed lines:")
    if not changed:
        print("  " + empty_side_message(label))
        return
    for number in sorted(changed):
        text = lines[number - 1] if 1 <= number <= len(lines) else ""
        print(f"  {number:>6}: {text}")


def middle_excerpt(text: str, maximum: int, marker: str) -> str:
    if maximum <= 0 or len(text) <= maximum:
        return text
    if maximum <= len(marker) + 2:
        return text[:maximum]
    available = maximum - len(marker)
    head = (available * 2) // 3
    tail = available - head
    return text[:head].rstrip() + marker + text[-tail:].lstrip()


def character_excerpt(lines: list[str], maximum: int) -> str:
    rendered = "\n".join(lines)
    if maximum <= 0 or len(rendered) <= maximum:
        return rendered
    if len(lines) == 1:
        return middle_excerpt(rendered, maximum, " ... (middle omitted) ... ")

    marker = "... (middle omitted to fit --max-code) ..."
    if maximum <= len(marker) + 4:
        return middle_excerpt(rendered, maximum, "...")
    available = max(2, maximum - len(marker) - 2)
    head_budget = (available * 2) // 3
    tail_budget = available - head_budget

    head: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + (1 if head else 0)
        if used + cost > head_budget:
            if not head:
                head.append(middle_excerpt(
                    line, head_budget, " ... (omitted) ... "
                ))
            break
        head.append(line)
        used += cost

    tail_reversed: list[str] = []
    used = 0
    for line in reversed(lines[len(head):]):
        cost = len(line) + (1 if tail_reversed else 0)
        if used + cost > tail_budget:
            if not tail_reversed:
                tail_reversed.append(middle_excerpt(
                    line, tail_budget, " ... (omitted) ... "
                ))
            break
        tail_reversed.append(line)
        used += cost

    tail = list(reversed(tail_reversed))
    return "\n".join(head + [marker] + tail)


def render_node(code: str, max_lines: int, max_code: int) -> str:
    lines = code.splitlines()
    if max_lines > 0 and len(lines) > max_lines:
        if max_lines == 1:
            lines = [lines[0] + " ... " + lines[-1].lstrip()]
        elif max_lines == 2:
            lines = [lines[0], "... " + lines[-1].lstrip()]
        else:
            head = max(1, (max_lines - 1) * 2 // 3)
            tail = max(1, max_lines - head - 1)
            omitted = len(lines) - head - tail
            lines = (
                lines[:head]
                + [f"... ({omitted} lines omitted) ..."]
                + lines[-tail:]
            )
    return character_excerpt(lines, max_code)


def needs_node_context(node: NodeRecord, changed: set[int]) -> bool:
    """Keep nodes only when they add structure absent from changed lines."""
    if node.kind in {
        "Lambda", "IfExp", "If", "While", "For", "With", "Try",
        "FunctionDef", "ClassDef",
    }:
        return True
    # A multiline statement is useful when the patch changes its beginning but
    # its unchanged tail is needed to understand the complete construct. An
    # isolated changed item inside a large mapping/list is already clearer in
    # the changed-line section and does not need the entire container repeated.
    return (
        node.end > node.start
        and node.start in changed
        and any(line not in changed for line in range(node.start, node.end + 1))
    )


def show_nodes(
    label: str,
    nodes: list[NodeRecord],
    changed: set[int],
    source_lines: list[str],
    max_code: int,
    max_lines: int,
    show_redundant: bool,
) -> None:
    print(f"\n{label} smallest meaningful CST nodes:")
    displayed = nodes if show_redundant else [
        node for node in nodes if needs_node_context(node, changed)
    ]
    if not displayed:
        if not changed:
            print("  " + empty_side_message(label))
        elif not any(is_code_line(source_lines, line) for line in changed):
            print("  (none; the changed lines contain only whitespace or comments)")
        elif nodes:
            print("  (omitted; statement nodes repeat the changed lines above)")
        else:
            print("  (none; no supported meaningful CST node overlaps the change)")
        return
    for node in displayed:
        print(f"  [{node.start}-{node.end}] {node.kind}")
        for line in render_node(node.code, max_lines, max_code).splitlines() or [""]:
            print(f"      {line}")


def show_control_delta(before: list[str], after: list[str]) -> None:
    removed = Counter(before) - Counter(after)
    added = Counter(after) - Counter(before)
    print("\nControl-flow CST changes:")
    if not removed and not added:
        print("  (none)")
        return
    for item, count in sorted(removed.items()):
        suffix = f" (x{count})" if count > 1 else ""
        print(f"  - {item}{suffix}")
    for item, count in sorted(added.items()):
        suffix = f" (x{count})" if count > 1 else ""
        print(f"  + {item}{suffix}")


def main() -> int:
    args = arguments()
    if args.max_code < 0:
        print("ERROR: --max-code must be zero or greater", file=sys.stderr)
        return 2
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
            show_nodes(
                "BEFORE", before_nodes, change.old_lines, before_lines,
                args.max_code, args.max_lines, args.nested,
            )
            show_nodes(
                "AFTER", after_nodes, change.new_lines, after_lines,
                args.max_code, args.max_lines, args.nested,
            )
            show_control_delta(before_controls, after_controls)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
