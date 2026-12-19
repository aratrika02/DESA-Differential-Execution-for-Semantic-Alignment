"""List the image changes (files the "SWE-bench" commit changed) that were
accepted under sandbox.allowed_head_changes, from reproduction.json.

    python experiment-3/stage_a/list_image_changes.py --batch 01
    python experiment-3/stage_a/list_image_changes.py --all
"""

from __future__ import annotations

import argparse

from common import BATCHES, batch_ids, instance_dir, read_json


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--all", action="store_true")
    args = parser.parse_args()
    batches = sorted(p.stem for p in BATCHES.glob("batch_*.txt")) if args.all else [args.batch]
    for b in batches:
        for iid in batch_ids(b):
            path = instance_dir(iid) / "reproduction.json"
            if not path.exists():
                continue
            ch = read_json(path).get("image_head_changes")
            if ch:
                diff = "\n".join(l for l in (ch.get("diff") or "").splitlines()
                                 if l.startswith(("+", "-")) and not l.startswith(("+++", "---")))
                print(f"{iid}: content changes {ch['files']}, permission-only changes "
                      f"{ch.get('mode_only_changes', 0)}" + (("\n    " + diff.replace("\n", "\n    ")) if diff else ""))


if __name__ == "__main__":
    main()
