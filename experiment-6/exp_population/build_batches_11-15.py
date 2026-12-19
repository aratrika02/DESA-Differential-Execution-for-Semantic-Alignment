"""Build batches 11-15 version 2 into archive_batches_11-15_v2/ (superseded by build_batches_11-16.py; owner decision 2026-12-13) from two labelled lists:
  kept_11-15.csv      7 instances kept from batches 11-15 version 1 (Astra and Opus agree, 15 min - 1 hour)
  labels_keep_list.csv 15 instances of the keep list (keep_list.csv) with their final labels
22 instances, in that order, dealt into batch_11 ... batch_15 of 5, 5, 4, 4, 4.
Also writes labels_batches_11-15.csv (one row per instance: batch, y, resolved, difficulty, label source).
Version 1 of batches 11-15 (make_batches.py + replace_instances.py) is kept in archive_batches_11-15_v1/.

    python experiment-6/exp_population/build_batches_11-15.py
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZES = [5, 5, 4, 4, 4]
kept = list(csv.DictReader(open(HERE / "kept_11-15.csv")))
keep = list(csv.DictReader(open(HERE / "labels_keep_list.csv")))
rows = ([{"instance_id": r["instance_id"], "y": r["y"], "resolved": r["resolved"], "difficulty": r["difficulty"],
          "from": "batches 11-15 v1 (kept_11-15.csv)", "label_source": r["label_source"]} for r in kept]
        + [{"instance_id": r["instance_id"], "y": r["y"], "resolved": r["resolved"], "difficulty": r["difficulty"],
            "from": "keep list (labels_keep_list.csv)", "label_source": r["label_source"]} for r in keep])
assert len(rows) == sum(SIZES) == len({r["instance_id"] for r in rows})
out, k = [], 0
for b, n in zip(range(11, 16), SIZES):
    chunk = rows[k:k + n]; k += n
    (HERE / "archive_batches_11-15_v2" / f"batch_{b}.txt").write_text("".join(f"{r['instance_id']}\n" for r in chunk))
    out += [{"batch": f"batch_{b}", **r} for r in chunk]
with open(HERE / "archive_batches_11-15_v2" / "labels_batches_11-15.csv", "w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
for r in out:
    print(r["batch"], r["instance_id"], r["y"], r["resolved"], r["difficulty"])
