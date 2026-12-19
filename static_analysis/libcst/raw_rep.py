#!/usr/bin/env python3
"""Print full LibCST trees for patch-changed Python files.

This script is read-only: it reads an SDSL input manifest and source files,
parses them with LibCST, and writes the CST representation to stdout.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import libcst as cst


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance_id", help="instance directory name under the work directory")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="SDSL root directory (default: current directory)",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path("work"),
        help="work directory, absolute or relative to --root (default: work)",
    )
    parser.add_argument(
        "--arms",
        nargs="+",
        default=["base", "gold", "candidate"],
        help="arms to inspect (default: base gold candidate)",
    )
    parser.add_argument(
        "--file",
        action="append",
        dest="files",
        help="repo-relative file to inspect; repeat for multiple files. "
        "Default: union of files changed by all patched arms",
    )
    return parser.parse_args()


def resolve_from_root(path: Path, root: Path) -> Path:
    return path if path.is_absolute() else root / path


def load_manifest(root: Path, work_dir: Path, instance_id: str) -> dict:
    work = resolve_from_root(work_dir, root)
    manifest_path = work / instance_id / "input_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest not found: {manifest_path}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def changed_files(manifest: dict) -> list[str]:
    files: set[str] = set()
    for arm, information in manifest.get("arms", {}).items():
        if arm != "base":
            files.update(information.get("files_changed", []))
    return sorted(files)


def source_root(root: Path, arm_information: dict) -> Path:
    return resolve_from_root(Path(arm_information["path"]), root)


def main() -> int:
    args = arguments()
    root = args.root.expanduser().resolve()

    try:
        manifest = load_manifest(root, args.work_dir, args.instance_id)
    except (FileNotFoundError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    available_arms = manifest.get("arms", {})
    unknown_arms = [arm for arm in args.arms if arm not in available_arms]
    if unknown_arms:
        print(
            f"ERROR: unknown arm(s): {', '.join(unknown_arms)}; "
            f"available: {', '.join(available_arms)}",
            file=sys.stderr,
        )
        return 2

    files = sorted(set(args.files)) if args.files else changed_files(manifest)
    if not files:
        print("No changed files were recorded in the manifest.", file=sys.stderr)
        return 1

    print(f"Instance: {args.instance_id}")
    print(f"Repository: {manifest.get('repo', '-')}")
    print("Selected files:")
    for relative in files:
        print(f"  {relative}")

    failures = 0
    for relative in files:
        if Path(relative).suffix != ".py":
            print(f"\nSkipping non-Python file: {relative}")
            continue

        for arm in args.arms:
            path = source_root(root, available_arms[arm]) / relative

            print("\n" + "=" * 80)
            print(f"INSTANCE: {args.instance_id}")
            print(f"ARM:      {arm}")
            print(f"FILE:     {relative}")
            print("=" * 80)

            if not path.is_file():
                print("File does not exist in this arm.")
                continue

            source = path.read_text(encoding="utf-8", errors="replace")
            try:
                module = cst.parse_module(source)
            except cst.ParserSyntaxError as error:
                failures += 1
                print(f"LibCST parse failure: {error}")
                continue

            # repr(), rather than module.code, displays the concrete syntax tree.
            print(repr(module))

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
