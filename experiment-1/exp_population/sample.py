"""Draw the Experiment 1 sample from the patches that passed check_patches.py.

Eligible = status "ok" in patch_check.csv, repo in --quota, not in exclusions.csv.
Each repo gets exactly the count given in --quota, drawn at random with --seed.

Writes sample.txt (one ID per line, no comments, so the existing CLIs can read it
with $(cat ...)) and sample_info.json (seed, quotas, counts per repo and category).

    python experiment-1/exp_population/sample.py --seed 1 \
        --quota django=33 pydata=9 sphinx-doc=8
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def repo_of(instance_id: str) -> str:
    return instance_id.split("__")[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--quota", nargs="+", required=True, metavar="REPO=COUNT")
    args = parser.parse_args()
    quota = {k: int(v) for k, v in (q.split("=") for q in args.quota)}

    with (HERE / "patch_check.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    excluded = set()
    excl_path = HERE / "exclusions.csv"
    if excl_path.exists():
        with excl_path.open(encoding="utf-8") as handle:
            excluded = {r["instance_id"] for r in csv.DictReader(handle)}

    category = {r["instance_id"]: r["category"] for r in rows}
    pools: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        iid = r["instance_id"]
        if r["status"] == "ok" and repo_of(iid) in quota and iid not in excluded:
            pools[repo_of(iid)].append(iid)

    for repo, n in quota.items():
        if n > len(pools[repo]):
            print(f"{repo}: quota {n} > eligible {len(pools[repo])}", file=sys.stderr)
            return 1

    rng = random.Random(args.seed)
    sample = []
    for repo in sorted(quota):
        sample += rng.sample(sorted(pools[repo]), quota[repo])
    sample.sort()

    (HERE / "sample.txt").write_text("".join(f"{i}\n" for i in sample), encoding="utf-8")
    info = {
        "seed": args.seed,
        "n": len(sample),
        "source": "patch_check.csv status=ok",
        "quota": quota,
        "eligible_per_repo": {r: len(pools[r]) for r in sorted(quota)},
        "excluded": sorted(excluded),
        "per_repo_category": {
            r: dict(sorted(Counter(category[i] for i in sample if repo_of(i) == r).items()))
            for r in sorted(quota)
        },
        "per_category": dict(sorted(Counter(category[i] for i in sample).items())),
    }
    (HERE / "sample_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
