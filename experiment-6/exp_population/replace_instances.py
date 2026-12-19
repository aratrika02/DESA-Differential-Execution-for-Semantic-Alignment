"""Replace instances in batches/batch_11-15 (run after make_batches.py). Two rounds, applied in order.

Round 1 (decided 2026-12-13). Removed (all resolved, fail developer tests, from the preliminary study):
  django__django-11292, django__django-13933  Astra label (0) conflicts with the hand label (drift); dropped from Exp 2
  django__django-15268                        Astra 0, Opus 1, hand label drift; dropped from Exp 3b
  pydata__xarray-4629                         drift lies outside the edited function the annotator sees; dropped from Exp 3b
No other resolved patch in pool.csv fails developer tests, so each is replaced by a resolved patch that
passes them (status ok, not already in a batch), drawn at random with --seed and placed in the same batch.

Round 2 (decided 2026-12-13, after building the annotator inputs). Removed:
  django__django-16819  the patch only adds methods between existing ones, so the frozen context rule
                        gives the annotator no base code
  django__django-13741  the patch also edits a docs file and a test file
Replacements: resolved, pass developer tests, not in a batch, no test or docs edits (test_or_doc_files = 0)
and at least one base-context block under the frozen annotator context rule (experiment-2 build_inputs.py,
patch from PatchDiff all_preds.jsonl). Candidates are shuffled with --seed + 1 and the first that pass are used.

Round 3 (decided 2026-12-13, after the Astra labels of rounds 1-2 were collected): change the split from
20 resolved / 5 unresolved to 13 resolved / 12 unresolved. Batches 11-13 become 3 resolved + 2 unresolved,
batches 14-15 2 resolved + 3 unresolved, so 1 resolved is removed from each of 11-13 and 2 from each of 14-15
(7 in total). Removals are drawn at random (seed --seed + 2) from each batch's resolved instances, without
looking at labels; django__django-7530, the only resolved patch that fails developer tests, is kept.
The 7 added unresolved patches: status ok, not in a batch, no test or docs edits, at least one base-context
block; candidates shuffled with --seed + 3, first that pass are used, dealt to batches 11-15 in order.

    python experiment-6/exp_population/replace_instances.py --seed 0
"""
import argparse, csv, json, random, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ROUND1 = ["django__django-11292", "django__django-13933", "django__django-15268", "pydata__xarray-4629"]
ROUND2 = ["django__django-16819", "django__django-13741"]
PREDS = (ROOT / "patchdiff_extracted/PatchDiff/data/tool_results"
         / "20241029_OpenHands-CodeAct-2.1-sonnet-20241022_verified/all_preds.jsonl")

ap = argparse.ArgumentParser(); ap.add_argument("--seed", type=int, required=True); args = ap.parse_args()
files = [HERE / "archive_batches_11-15_v1" / f"batch_{b}.txt" for b in range(11, 16)]   # version 1   # batches 00-10 are not touched
batches = {f: f.read_text().split() for f in files}
rows = [r for r in csv.DictReader(open(HERE / "pool.csv"))
        if r["status"] == "ok" and r["resolved"] == "resolved" and r["dev_test_fail"] != "True"]


def has_context(iid):
    sys.path.insert(0, str(ROOT / "experiment-2" / "ground_truth_labelling"))
    import build_inputs, tempfile
    preds = {d["instance_id"]: d["model_patch"] for d in map(json.loads, open(PREDS))}
    meta = {d["instance_id"]: d for d in map(json.loads, open(build_inputs.DATASET))}
    tmp = Path(tempfile.mkdtemp())
    (tmp / iid).mkdir(); (tmp / iid / "patch.diff").write_text(preds[iid])
    build_inputs.LOGS = tmp
    return len(build_inputs.build(iid, meta)["base_context"]) > 0


def replace(remove, new_ids):
    new = iter(new_ids)
    for f, ids in batches.items():
        out = sorted(next(new) if i in remove else i for i in ids)
        for old, i in zip(sorted(set(ids) - set(out)), sorted(set(out) - set(ids))):
            print(f"{f.stem}: {old} -> {i}")
        batches[f] = out


in_batches = lambda: {i for b in batches.values() for i in b}
# round 1
pool = sorted(r["instance_id"] for r in rows if r["instance_id"] not in in_batches())
replace(ROUND1, random.Random(args.seed).sample(pool, len(ROUND1)))
# round 2
cand = sorted(r["instance_id"] for r in rows if r["instance_id"] not in in_batches()
              and r["instance_id"] not in ROUND2 and r["test_or_doc_files"] == "0")
random.Random(args.seed + 1).shuffle(cand)
picked = []
for i in cand:
    if len(picked) == len(ROUND2):
        break
    if has_context(i):
        picked.append(i)
    else:
        print(f"skip {i}: no base context")
replace(ROUND2, picked)
# round 3
REMOVE3 = {11: 1, 12: 1, 13: 1, 14: 2, 15: 2}
KEEP = {"django__django-7530"}
allrows = {r["instance_id"]: r for r in csv.DictReader(open(HERE / "pool.csv"))}
rng = random.Random(args.seed + 2)
removed = {}
for f in files:
    b = int(f.stem[-2:])
    res = sorted(i for i in batches[f] if allrows[i]["resolved"] == "resolved" and i not in KEEP)
    removed[f] = rng.sample(res, REMOVE3[b])
cand = sorted(i for i, r in allrows.items() if r["status"] == "ok" and r["resolved"] == "unresolved"
              and i not in in_batches() and r["test_or_doc_files"] == "0")
random.Random(args.seed + 3).shuffle(cand)
need, picked = sum(REMOVE3.values()), []
for i in cand:
    if len(picked) == need:
        break
    if has_context(i):
        picked.append(i)
    else:
        print(f"skip {i}: no base context")
new = iter(picked)
for f in files:
    for old in removed[f]:
        i = next(new)
        print(f"{f.stem}: {old} -> {i}")
        batches[f] = sorted([x for x in batches[f] if x != old] + [i])
for f, ids in batches.items():
    f.write_text("".join(f"{i}\n" for i in ids))
