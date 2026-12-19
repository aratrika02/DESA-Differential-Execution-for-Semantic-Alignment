"""Build batches 11-16 (version 3, owner decision 2026-12-13): 30 instances, 6 batches of 5.
  kept_11-15.csv                  7 kept from batches 11-15 version 1 (Astra and Opus agree)
  labels_keep_list.csv           15 keep-list instances with their final labels
  labels_hard_unresolved_10.csv   8 hard unresolved instances that Opus also labelled
                                  (django-13449 and django-15957, Astra only, are left out)
In that order, dealt into batch_11 ... batch_16. Writes labels_batches_11-16.csv.
Earlier versions: archive_batches_11-15_v1/ (make_batches.py + replace_instances.py),
archive_batches_11-15_v2/ (build_batches_11-15.py).

    python experiment-6/exp_population/build_batches_11-16.py
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
pool = {r["instance_id"]: r for r in csv.DictReader(open(HERE / "pool.csv"))}
rows = []
for f, origin in (("kept_11-15.csv", "batches 11-15 v1 (kept_11-15.csv)"),
                  ("labels_keep_list.csv", "keep list (labels_keep_list.csv)"),
                  ("labels_hard_unresolved_10.csv", "hard unresolved (labels_hard_unresolved_10.csv)")):
    for r in csv.DictReader(open(HERE / f)):
        if f.startswith("labels_hard") and not r["opus"]:
            continue
        i = r["instance_id"]
        rows.append({"instance_id": i, "y": r["y"], "resolved": pool[i]["resolved"],
                     "difficulty": pool[i]["difficulty"], "from": origin, "label_source": r["label_source"]})
assert len(rows) == 30 == len({r["instance_id"] for r in rows})
out = []
for k, b in enumerate(range(11, 17)):
    chunk = rows[5 * k:5 * k + 5]
    (HERE / "batches" / f"batch_{b}.txt").write_text("".join(f"{r['instance_id']}\n" for r in chunk))
    out += [{"batch": f"batch_{b}", **r} for r in chunk]
with open(HERE / "labels_batches_11-16.csv", "w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
for r in out:
    print(r["batch"], r["instance_id"], r["y"], r["resolved"], r["difficulty"])
