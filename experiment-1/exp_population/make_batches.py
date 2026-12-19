"""Split sample.txt into 10 batches of 5, with django > pydata >= sphinx in each batch.

Per-batch counts (fixed; totals 33 / 9 / 8). With 5 per batch this is the only
split that satisfies the rule:

    batch     django  pydata  sphinx
    01-08       3       1       1
    09          4       1       0
    10          5       0       0

Within each repo the instances are shuffled with --seed, then dealt out in order.
Writes batches/batch_01.txt ... batch_10.txt (one ID per line). Run
batch_categories.py afterwards to rebuild batches/batch_categories.csv.

    python experiment-1/exp_population/make_batches.py --seed 1
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN = [(3, 1, 1)] * 8 + [(4, 1, 0), (5, 0, 0)]  # (django, pydata, sphinx-doc)
REPOS = ("django", "pydata", "sphinx-doc")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()

    ids = [l.strip() for l in (HERE / "sample.txt").open(encoding="utf-8") if l.strip()]
    pools = {r: sorted(i for i in ids if i.split("__")[0] == r) for r in REPOS}
    for k, repo in enumerate(REPOS):
        need = sum(p[k] for p in PLAN)
        if need != len(pools[repo]):
            print(f"{repo}: plan needs {need}, sample has {len(pools[repo])}", file=sys.stderr)
            return 1
    if sum(len(v) for v in pools.values()) != len(ids):
        print("sample contains repos outside the plan", file=sys.stderr)
        return 1

    rng = random.Random(args.seed)
    for repo in REPOS:
        rng.shuffle(pools[repo])

    out = HERE / "batches"
    out.mkdir(exist_ok=True)
    for b, counts in enumerate(PLAN, start=1):
        batch = []
        for repo, n in zip(REPOS, counts):
            batch += pools[repo][:n]
            pools[repo] = pools[repo][n:]
        batch.sort()
        name = f"batch_{b:02d}"
        (out / f"{name}.txt").write_text("".join(f"{i}\n" for i in batch), encoding="utf-8")
        print(f"{name}: django {counts[0]}  pydata {counts[1]}  sphinx {counts[2]}")
    print(f"wrote {len(PLAN)} batches -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
