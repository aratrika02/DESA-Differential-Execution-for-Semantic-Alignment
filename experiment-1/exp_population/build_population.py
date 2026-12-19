"""Build and check the Experiment 1 population: unresolved OpenHands candidates.

Unresolved = SWE-bench Verified (500) - resolved - no_generation - no_logs.
Checks that failed_patch_categories.csv covers exactly that set, and that none of
the 20 instances already used to build SDSL leak into it.

    python experiment-1/exp_population/build_population.py
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUBMISSION = "20241029_OpenHands-CodeAct-2.1-sonnet-20241022"
DATASET = ROOT / "cache" / "dataset" / "swe_bench_verified.jsonl"
RESULTS = ROOT / "cache" / SUBMISSION / "results.json"
DEV_SET = ROOT / "seeds" / "intent_scoring_eval.txt"
CATEGORIES = HERE / "failed_patch_categories.csv"


def main() -> int:
    ids = {json.loads(line)["instance_id"] for line in DATASET.open(encoding="utf-8")}
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    excluded = set().union(*(results.get(k, []) for k in ("resolved", "no_generation", "no_logs")))
    unresolved = ids - excluded

    with CATEGORIES.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    in_csv = {r["instance_id"] for r in rows}

    ok = True
    print(f"dataset {len(ids)}  resolved {len(results.get('resolved', []))}  "
          f"no_generation {len(results.get('no_generation', []))}  "
          f"no_logs {len(results.get('no_logs', []))}  -> unresolved {len(unresolved)}")
    print(f"csv rows {len(rows)}  unique ids {len(in_csv)}")
    for name, diff in (("in csv, not unresolved", in_csv - unresolved),
                       ("unresolved, not in csv", unresolved - in_csv)):
        if diff:
            ok = False
            print(f"MISMATCH {name}: {sorted(diff)}")
    if len(rows) != len(in_csv):
        ok = False
        print("MISMATCH: duplicate ids in csv")

    dev = {l.strip() for l in DEV_SET.open(encoding="utf-8") if l.strip() and not l.startswith("#")}
    leak = in_csv & dev
    if leak:
        ok = False
        print(f"LEAK: development instances in population: {sorted(leak)}")

    print("categories:", dict(sorted(Counter(r["category"] for r in rows).items())))
    (HERE / "unresolved_all.txt").write_text("".join(f"{i}\n" for i in sorted(unresolved)),
                                             encoding="utf-8")
    print(f"wrote {HERE / 'unresolved_all.txt'}")
    print("OK" if ok else "CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
