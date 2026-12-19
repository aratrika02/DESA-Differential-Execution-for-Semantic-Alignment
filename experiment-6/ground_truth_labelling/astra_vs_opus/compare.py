"""Astra vs Opus 5.5 labels on experiment-6 batches 11-15 (one run each, same prompt and inputs).

Reads ../llm_labels_astra.csv and ../llm_labels_opus.csv (raw annotator labels; the owner's hand-label
override for django-7530 is not applied here), keeps the instances in batch_11-15, and writes
comparison.csv plus agreement and Cohen's kappa (95% CI: percentile bootstrap over instances,
10,000 resamples, seed 0). Instances whose Opus answer is invalid are reported and left out.

    python experiment-6/ground_truth_labelling/astra_vs_opus/compare.py [--set batches|keep|both]
"""
import argparse, csv, json, random
from pathlib import Path

HERE = Path(__file__).resolve().parent
GT, ROOT = HERE.parent, HERE.parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--set", choices=["batches", "keep", "both", "hard"], default="batches",
                help="batches = batch_11-15; keep = exp_population/keep_list.csv; both = the two together; hard = exp_population/hard_unresolved_10.csv")
args = ap.parse_args()
batch_ids = [i for b in range(11, 17) for i in (ROOT / f"experiment-6/exp_population/batches/batch_{b}.txt").read_text().split()]   # batches 11-16
keep_ids = [r["instance_id"] for r in csv.DictReader(open(ROOT / "experiment-6/exp_population/keep_list.csv"))]
hard_ids = [r["instance_id"] for r in csv.DictReader(open(ROOT / "experiment-6/exp_population/hard_unresolved_10.csv"))]
ids = {"batches": batch_ids, "keep": keep_ids, "both": batch_ids + keep_ids, "hard": hard_ids}[args.set]
ids = list(dict.fromkeys(ids))   # batches 11-15 v2 contain the keep list: count each instance once
SUFFIX = "" if args.set == "batches" else f"_{args.set}"
pool = {r["instance_id"]: r for r in csv.DictReader(open(ROOT / "experiment-6/exp_population/pool.csv"))}
A = {r["instance_id"]: r for r in csv.DictReader(open(GT / "llm_labels_astra.csv"))}
O = {r["instance_id"]: r for r in csv.DictReader(open(GT / "llm_labels_opus.csv"))}


def valid(tag, iid):
    f = GT / "llm_runs" / tag / iid / "run1.json"
    if not f.exists():
        return False, None
    rec = json.load(open(f))
    return rec.get("valid", False), rec.get("label")


rows, skipped = [], []
for i in ids:
    va, la = valid("astra", i)
    vo, lo = valid("opus", i)
    if not (va and vo) or la not in ("0", "1") or lo not in ("0", "1"):
        skipped.append(f"{i} (astra valid={va} label={la}; opus valid={vo} label={lo})")
        continue
    rows.append({"instance_id": i, "resolved": pool[i]["resolved"], "astra": la, "opus": lo,
                 "agree": la == lo, "astra_conf": A[i]["confidence"], "opus_conf": O[i]["confidence"]})
with (HERE / f"comparison{SUFFIX}.csv").open("w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def kappa(p):
    n = len(p); po = sum(a == b for a, b in p) / n
    pa = sum(a for a, _ in p) / n; pb = sum(b for _, b in p) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (None if pe == 1 else (po - pe) / (1 - pe)), po


def report(name, sub):
    p = [(int(r["astra"]), int(r["opus"])) for r in sub]
    k, po = kappa(p)
    rng = random.Random(0)
    ks = sorted(x for x in (kappa([rng.choice(p) for _ in p])[0] for _ in range(10000)) if x is not None)
    cm = {c: sum(q == c for q in p) for c in ((1, 1), (1, 0), (0, 1), (0, 0))}
    print(f"{name}: n={len(p)}  agreement={po:.3f}  kappa={k:.3f}  95% CI [{ks[int(.025*len(ks))]:.2f}, {ks[int(.975*len(ks))-1]:.2f}]")
    print(f"   astra 1/opus 1: {cm[1,1]}  astra 1/opus 0: {cm[1,0]}  astra 0/opus 1: {cm[0,1]}  astra 0/opus 0: {cm[0,0]}")


report("all", rows)
for name in ("resolved", "unresolved"):
    sub = [r for r in rows if r["resolved"] == name]
    if sub:
        report(name, sub)
print("left out:", skipped or "none")
print("disagreements:", [(r["instance_id"], r["resolved"][0], "A" + r["astra"], "O" + r["opus"]) for r in rows if not r["agree"]])
