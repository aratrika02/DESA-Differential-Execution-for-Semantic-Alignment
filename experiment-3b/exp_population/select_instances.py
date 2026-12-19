"""Experiment 3b: choose 20 'likely no drift' instances + 2 likely positives (decided 2026-11-16).

    python experiment-3b/exp_population/select_instances.py

Pool: SWE-bench Verified, difficulty '<15 min fix', resolved by OpenHands CodeAct 2.1 (Claude 3.5 Sonnet),
repos django / xarray / sphinx.
Clean set (20): not in PatchDiff's developer-test failures (RQ1_OpenHands_runall.json) and not in earlier
studies (experiment-3 batches, experiment-5 inspected batches, seeds/, docs/results.md).
Split 12 django / 3 xarray / 5 sphinx (xarray has only 3 eligible). Random, seed 0, from the sorted pool.
Likely positives (2): pydata__xarray-4629 (owner) and django__django-15268 (2026-11-16, replaces sphinx-doc__sphinx-9230,
whose 5.7 MB patch of generated _build/ files cannot be turned into an annotator input). Both fail developer tests
and are hand-labelled drift = yes in docs/results.md; 15268 is "1-4 hours", not "<15 min fix".
"""
import csv, glob, json, random, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # SDSL/
OUT = Path(__file__).resolve().parent
SEED, SPLIT = 0, {"django": 12, "pydata": 3, "sphinx-doc": 5}
POSITIVES = ["pydata__xarray-4629", "django__django-15268"]

diff = {r["instance_id"]: r["difficulty"] for r in csv.DictReader(open(ROOT / "cache/dataset/verified_difficulty.csv"))}
resolved = set(json.load(open(ROOT / "cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/results.json"))["resolved"])
dev_fail = set(json.load(open(ROOT / "patchdiff_extracted/PatchDiff/results/RQ1_OpenHands_runall.json")))
earlier = set()
for pat in ["experiment-3/exp_population/batches/*.txt", "experiment-5/initial_testing/exp_population/batches/*.txt",
            "seeds/*.txt", "docs/results.md"]:
    for f in glob.glob(str(ROOT / pat)):
        earlier |= set(re.findall(r"[a-z-]+__[a-z-]+-\d+", Path(f).read_text(errors="ignore")))

rng = random.Random(SEED)
chosen, pools = [], {}
for owner, n in SPLIT.items():
    pool = sorted((i for i in resolved if i.startswith(owner + "__") and diff.get(i) == "<15 min fix"
                   and i not in dev_fail and i not in earlier), key=lambda i: int(i.rsplit("-", 1)[1]))
    pools[owner] = len(pool)
    chosen += sorted(rng.sample(pool, n), key=lambda i: int(i.rsplit("-", 1)[1]))
for p in POSITIVES:
    assert p in dev_fail and p in resolved, p   # difficulty not required for positives (15268 is "1-4 hours")

(OUT / "clean_20.txt").write_text("\n".join(chosen) + "\n")
(OUT / "likely_positives_2.txt").write_text("\n".join(POSITIVES) + "\n")
json.dump({"seed": SEED, "split": SPLIT, "eligible_pool_sizes": pools, "clean": chosen, "likely_positives": POSITIVES},
          open(OUT / "selection.json", "w"), indent=2)
print(pools); print("\n".join(chosen)); print("positives:", POSITIVES)
