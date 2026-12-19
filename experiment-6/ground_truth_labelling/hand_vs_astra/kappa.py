"""Cohen's kappa between the hand labels and the Astra labels in pairs.csv (from collect_pairs.py).

Two sets: all pairs, and all pairs except the 4 few-shot examples (their hand labels are in Astra's
prompt for every other instance, and Astra labelled them leave-one-out). 95% CI: percentile bootstrap
over instances, 10,000 resamples, seed 0 (resamples where kappa is undefined are skipped).

    python experiment-6/ground_truth_labelling/hand_vs_astra/kappa.py
"""
import csv, random
from pathlib import Path

rows = list(csv.DictReader(open(Path(__file__).resolve().parent / "pairs.csv")))


def kappa(pairs):
    n = len(pairs)
    po = sum(h == a for h, a in pairs) / n
    ph, pa = sum(h for h, _ in pairs) / n, sum(a for _, a in pairs) / n
    pe = ph * pa + (1 - ph) * (1 - pa)
    return None if pe == 1 else (po - pe) / (1 - pe), po


def report(name, sub):
    pairs = [(int(r["hand"]), int(r["astra"])) for r in sub]
    k, po = kappa(pairs)
    if k is None or len({h for h, _ in pairs}) < 2:
        print(f"{name}: n={len(pairs)}  agreement={po:.3f}  kappa not meaningful: every hand label is the same")
        return
    cm = {(h, a): sum(p == (h, a) for p in pairs) for h in (0, 1) for a in (0, 1)}
    rng, ks = random.Random(0), []
    for _ in range(10000):
        s = [rng.choice(pairs) for _ in pairs]
        kk = kappa(s)[0]
        if kk is not None:
            ks.append(kk)
    ks.sort()
    lo, hi = ks[int(0.025 * len(ks))], ks[int(0.975 * len(ks)) - 1]
    print(f"{name}: n={len(pairs)}  agreement={po:.3f}  kappa={k:.3f}  95% CI [{lo:.2f}, {hi:.2f}] "
          f"({len(ks)} resamples)")
    print(f"   hand 1 / Astra 1: {cm[1,1]}   hand 1 / Astra 0: {cm[1,0]}   "
          f"hand 0 / Astra 1: {cm[0,1]}   hand 0 / Astra 0: {cm[0,0]}")


owner = [r for r in rows if r["hand_source"].startswith("owner")]
report("owner's hand labels", owner)
report("owner's hand labels, without the 4 few-shot examples", [r for r in owner if r["few_shot_example"] != "True"])
report("owner's hand labels + docs/results.md 'no drift' instances", rows)
report("same, without the 4 few-shot examples", [r for r in rows if r["few_shot_example"] != "True"])
