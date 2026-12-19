"""Download SWE-bench Verified once and cache it locally, answer-fields removed.

    python -m input.scripts.cache_dataset [--cache cache]

Writes cache/dataset/swe_bench_verified.jsonl containing only:

    instance_id, repo, base_commit, patch, problem_statement

`test_patch`, `FAIL_TO_PASS` and `PASS_TO_PASS` are dropped here, at the disk
boundary.  After this runs, the answer is not on your machine in this cache at
all -- so it cannot leak into an analyser by accident later.

Run this once.  Everything after it works offline.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..loader import DATASET_NAME, DATASET_SPLIT, dataset_cache_path, sanitise_row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", default="cache", type=Path)
    args = parser.parse_args()

    from datasets import load_dataset  # imported late: only needed here

    print(f"downloading {DATASET_NAME} [{DATASET_SPLIT}] ...")
    data = load_dataset(DATASET_NAME, split=DATASET_SPLIT)

    out = dataset_cache_path(args.cache)
    out.parent.mkdir(parents=True, exist_ok=True)

    repos: dict[str, int] = {}
    with out.open("w", encoding="utf-8") as handle:
        for row in data:
            clean = sanitise_row(dict(row))
            handle.write(json.dumps(clean, sort_keys=True) + "\n")
            repos[clean["repo"]] = repos.get(clean["repo"], 0) + 1

    print(f"wrote {len(data)} rows -> {out}")
    print("\nrepository distribution:")
    for repo, count in sorted(repos.items(), key=lambda kv: -kv[1]):
        share = 100.0 * count / len(data)
        print(f"  {count:4d}  {share:5.1f}%  {repo}")
    print(f"\n{len(repos)} repositories. You need a profile for each one you analyse.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
