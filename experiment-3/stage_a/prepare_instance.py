"""Stage A, Step 0: build the issue-only instance object.

Reads cache/dataset/swe_bench_verified.jsonl and keeps only the fields Stage A
may see. The gold `patch` (and any other evaluation field) is never copied.

    python experiment-3/stage_a/prepare_instance.py --batch 00
    python experiment-3/stage_a/prepare_instance.py --ids django__django-14434

Writes outputs/stage_a/<instance_id>/instance.json.
"""

from __future__ import annotations

import argparse
import json

from common import ROOT, batch_ids, instance_dir, write_json

DATASET = ROOT / "cache" / "dataset" / "swe_bench_verified.jsonl"
ALLOWED = ("instance_id", "repo", "base_commit", "problem_statement")


def load_instances(ids: list[str]) -> dict[str, dict]:
    wanted, found = set(ids), {}
    with DATASET.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row["instance_id"] in wanted:
                found[row["instance_id"]] = {k: row[k] for k in ALLOWED}
    missing = wanted - set(found)
    if missing:
        raise SystemExit(f"not in dataset: {sorted(missing)}")
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    ids = batch_ids(args.batch) if args.batch else args.ids
    for iid, inst in load_instances(ids).items():
        write_json(instance_dir(iid) / "instance.json", inst)
        print(f"{iid}: issue {len(inst['problem_statement'])} chars")


if __name__ == "__main__":
    main()
