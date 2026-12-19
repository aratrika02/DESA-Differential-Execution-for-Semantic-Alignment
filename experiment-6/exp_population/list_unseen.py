"""List the usable instances in pool.csv (status ok) that have not been looked at so far, by difficulty.

"Looked at" = in any experiment's batch files, the experiment 1 sample, experiment 3b's clean_20 /
likely_positives_2, seeds/, docs/results.md, experiment 5's initial batches, any annotator run file
(experiment-*/ground_truth_labelling/llm_runs), or any experiment 6 draft draw (DRAFT below: instances
drawn into batches 11-15 at some point on 2026-12-13 and later replaced).
Writes unseen_medium_hard.csv: difficulty '15 min - 1 hour' (medium) or '1-4 hours' / '>4 hours' (hard).

    python experiment-6/exp_population/list_unseen.py

Run once on 2026-12-13, before the keep list was labelled; unseen_medium_hard.csv is that snapshot.
Rerunning it now excludes the keep list (it has annotator runs and is in batches 11-15 version 2).
"""
import csv, glob, json, re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAT = r"[a-z-]+__[a-z-]+-\d+"
DRAFT = """django__django-11179 django__django-14493 django__django-14999 django__django-16502 sphinx-doc__sphinx-8269
django__django-13401 django__django-14608 django__django-15572 django__django-15916 sphinx-doc__sphinx-8621
django__django-13658 django__django-14007 django__django-15525 django__django-16485 pydata__xarray-2905
django__django-12050 django__django-12262 django__django-13028 django__django-13569 django__django-15814
django__django-11551 django__django-13363 django__django-14053 django__django-16661 sphinx-doc__sphinx-7454
django__django-16819 django__django-13741 django__django-13670 django__django-13089 django__django-12143
django__django-16662 django__django-16145""".split()

files = (glob.glob(str(ROOT / "experiment-*/exp_population/batches/*.txt"))
         + [str(ROOT / p) for p in ("experiment-1/exp_population/sample.txt", "experiment-3b/exp_population/clean_20.txt",
                                     "experiment-3b/exp_population/likely_positives_2.txt", "docs/results.md")]
         + glob.glob(str(ROOT / "seeds/*.txt")) + glob.glob(str(ROOT / "experiment-5/initial_testing/exp_population/batches/*.txt")))
seen = set(DRAFT)
for f in files:
    seen |= set(re.findall(PAT, Path(f).read_text(errors="ignore")))
for f in glob.glob(str(ROOT / "experiment-*/ground_truth_labelling/llm_runs/**/run*.json"), recursive=True):
    seen.add(json.load(open(f))["instance_id"])

pool = [r for r in csv.DictReader(open(HERE / "pool.csv")) if r["status"] == "ok"]
left = [r for r in pool if r["instance_id"] not in seen]
mh = [r for r in left if r["difficulty"] in ("15 min - 1 hour", "1-4 hours", ">4 hours")]
cols = ["instance_id", "repo", "difficulty", "resolved", "dev_test_fail", "test_or_doc_files", "apply_note"]
with open(HERE / "unseen_medium_hard.csv", "w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=cols); w.writeheader()
    w.writerows({c: r[c] for c in cols} for r in sorted(mh, key=lambda r: (r["difficulty"], r["resolved"], r["instance_id"])))
print(f"usable {len(pool)}; looked at {len(pool) - len(left)}; not looked at {len(left)}; medium/hard {len(mh)}")
print(Counter((r["difficulty"], r["resolved"]) for r in left))
