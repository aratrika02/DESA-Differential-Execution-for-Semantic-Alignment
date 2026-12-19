"""Collect every instance that has both a hand drift label and an Astra label.

Hand labels: the owner's list (2026-12-13; see OWNER and DEV_FAIL below), plus, marked by their source,
the instances that the preliminary study (docs/results.md) labels no drift.
Astra labels (openai/gpt-6-astra, prompt gt-annotate-v1): every run file under
experiment-*/ground_truth_labelling/llm_runs/ plus the experiment-1 pilot (leave-one-out, pilot 2,
experiment-1/ground_truth_labelling/pilot/pilot_results.csv) for the 4 few-shot examples.
An instance's Astra label is the majority of its valid runs (all runs agree for every instance here).

    python experiment-6/ground_truth_labelling/hand_vs_astra/collect_pairs.py
"""
import csv, glob, json, re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / "pairs.csv"
FEW_SHOT = {"django__django-14434", "django__django-12663", "pydata__xarray-6461", "django__django-13406"}

# Owner's hand labels (given 2026-12-13): the 4 few-shot examples, sphinx-8035 drift, and every instance
# that fails developer-written tests (PatchDiff RQ1_OpenHands_runall.json) drift.
DEV_FAIL = set(json.load(open(ROOT / "patchdiff_extracted/PatchDiff/results/RQ1_OpenHands_runall.json")))
OWNER = {"django__django-14434": 0, "django__django-12663": 1, "pydata__xarray-6461": 1,
         "django__django-13406": 1, "sphinx-doc__sphinx-8035": 1}
hand = {}   # iid -> (label, source)
for iid in DEV_FAIL:
    hand[iid] = (1, "owner: fails developer tests")
for iid, y in OWNER.items():
    hand[iid] = (y, "owner: listed")
# Owner (2026-12-13): agrees with Astra's labels on experiment-6 batches 07 and 08 (all aligned, y = 0).
# Not blind: given after seeing Astra's labels.
for b in ("07", "08"):
    for iid in (ROOT / f"experiment-6/exp_population/batches/batch_{b}.txt").read_text().split():
        hand[iid] = (0, f"owner: agrees with Astra (batch_{b})")
# Extra, used only for the second set in kappa.py: instances the preliminary study (docs/results.md,
# 'Drift' column) labels 'no' and that are not in the owner's list.
for line in (ROOT / "docs/results.md").read_text().splitlines():
    m = re.match(r"\|\s*\d+\s*\|\s*`([^`]+)`\s*\|\s*(yes|no)\s*\|", line)
    if m and m.group(2) == "no" and m.group(1) not in hand:
        hand[m.group(1)] = (0, "docs/results.md: drift = no")

runs = {}
for f in glob.glob(str(ROOT / "experiment-*/ground_truth_labelling/llm_runs/**/run*.json"), recursive=True):
    d = json.load(open(f))
    if "astra" not in str(d.get("model", "")) or not d.get("valid", True) or d.get("label") not in ("0", "1"):
        continue
    runs.setdefault(d["instance_id"], []).append((Path(f).relative_to(ROOT).parts[0], d["label"]))
for r in csv.DictReader(open(ROOT / "experiment-1/ground_truth_labelling/pilot/pilot_results.csv")):
    runs.setdefault(r["instance_id"], []).append(("experiment-1 pilot (leave-one-out)", r["llm_label"]))

rows = []
for iid, (h, hsrc) in hand.items():
    if iid not in runs:
        continue
    src = runs[iid]
    labels = Counter(l for _, l in src)
    rows.append({"instance_id": iid, "hand": h, "hand_source": hsrc, "astra": int(labels.most_common(1)[0][0]),
                 "astra_runs": ";".join(l for _, l in src),
                 "astra_source": ";".join(sorted({s for s, _ in src})),
                 "few_shot_example": iid in FEW_SHOT, "dev_test_fail": iid in DEV_FAIL})
with OUT.open("w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(hand), "hand labels;", len(rows), "with an Astra label ->", OUT)
print("no Astra label:", sorted(set(hand) - set(runs)))
