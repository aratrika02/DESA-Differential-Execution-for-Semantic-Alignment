"""Owner's keep list (2026-12-13), from unseen_medium_hard.csv.

Named by the owner: django-12708, sphinx-9461, sphinx-11510, pydata-xarray-3305 ("305"), pydata-xarray-3677,
sphinx-10466. Plus 10 resolved medium ('15 min - 1 hour') django instances picked at random (seed 0) from
the unseen list, keeping only those with no test or docs edits and at least one base-context block under
the frozen annotator context rule (as for batches 11-15).
Then DROP (owner, 2026-12-13, after the Astra and Opus labels): django-13343 removed (Astra drift, Opus aligned).
Writes keep_list.csv (15 instances).

    python experiment-6/exp_population/make_keep_list.py
"""
import csv, json, random, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAMED = ["django__django-12708", "sphinx-doc__sphinx-9461", "sphinx-doc__sphinx-11510",
         "pydata__xarray-3305", "pydata__xarray-3677", "sphinx-doc__sphinx-10466"]
PREDS = (ROOT / "patchdiff_extracted/PatchDiff/data/tool_results"
         / "20241029_OpenHands-CodeAct-2.1-sonnet-20241022_verified/all_preds.jsonl")
sys.path.insert(0, str(ROOT / "experiment-2" / "ground_truth_labelling"))
import build_inputs  # noqa: E402

preds = {d["instance_id"]: d["model_patch"] for d in map(json.loads, open(PREDS))}
meta = {d["instance_id"]: d for d in map(json.loads, open(build_inputs.DATASET))}


def n_context(iid):
    tmp = Path(tempfile.mkdtemp()); (tmp / iid).mkdir(); (tmp / iid / "patch.diff").write_text(preds[iid])
    build_inputs.LOGS = tmp
    return len(build_inputs.build(iid, meta)["base_context"])


rows = {r["instance_id"]: r for r in csv.DictReader(open(HERE / "unseen_medium_hard.csv"))}
for i in NAMED:
    assert i in rows, i
cand = sorted(i for i, r in rows.items() if r["repo"] == "django" and r["resolved"] == "resolved"
              and r["difficulty"] == "15 min - 1 hour" and r["test_or_doc_files"] == "0")
random.Random(0).shuffle(cand)
picked = []
for i in cand:
    if len(picked) == 10:
        break
    if n_context(i) > 0:
        picked.append(i)
    else:
        print(f"skip {i}: no base context")
DROP = ["django__django-13343"]
picked = [i for i in picked if i not in DROP]
out = []
for i, how in [(i, "named by owner") for i in NAMED] + [(i, "random pick (seed 0)") for i in picked]:
    r = rows[i]
    out.append({"instance_id": i, "repo": r["repo"], "difficulty": r["difficulty"], "resolved": r["resolved"],
                "test_or_doc_files": r["test_or_doc_files"], "base_context_blocks": n_context(i), "how": how})
with open(HERE / "keep_list.csv", "w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
for r in out:
    print(r["instance_id"], r["difficulty"], r["resolved"], "ctx", r["base_context_blocks"], "testdoc", r["test_or_doc_files"], r["how"])
