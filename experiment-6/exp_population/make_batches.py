"""Draw 25 instances from pool.csv (status=ok) and split them into 5 batches of 5.

Each batch: 4 resolved + 1 unresolved (80 / 20). Of the 4 resolved, 1 fails developer-written tests
(PatchDiff RQ1, dev_test_fail in pool.csv) and 3 do not. Each group is drawn at random with --seed
from its sorted list, then dealt out in order. Batches are numbered on from
experiment-4b's batch_00-10, so they are batch_11 ... batch_15.

    python experiment-6/exp_population/make_batches.py --seed 0

Then run replace_instances.py --seed 0 to get the final batches.
"""
import argparse, csv, random
from pathlib import Path

HERE = Path(__file__).resolve().parent
N_BATCH, PER = 5, {"resolved_devfail": 1, "resolved_ok": 3, "unresolved": 1}
FIRST = 11

ap = argparse.ArgumentParser(); ap.add_argument("--seed", type=int, required=True); args = ap.parse_args()
rows = [r for r in csv.DictReader(open(HERE / "pool.csv")) if r["status"] == "ok"]
rng = random.Random(args.seed)
def group(r):
    if r["resolved"] != "resolved":
        return r["resolved"]
    return "resolved_devfail" if r["dev_test_fail"] == "True" else "resolved_ok"
picks = {k: rng.sample(sorted(r["instance_id"] for r in rows if group(r) == k), n * N_BATCH)
         for k, n in PER.items()}
out = HERE / "archive_batches_11-15_v1"; out.mkdir(exist_ok=True)   # version 1; batches/ holds version 2
info = {r["instance_id"]: r for r in rows}
for b in range(N_BATCH):
    batch = sorted(i for k, n in PER.items() for i in picks[k][b * n:(b + 1) * n])
    name = f"batch_{FIRST + b:02d}"
    (out / f"{name}.txt").write_text("".join(f"{i}\n" for i in batch))
    print(name, ", ".join(f"{i} ({group(info[i])})" for i in batch))
