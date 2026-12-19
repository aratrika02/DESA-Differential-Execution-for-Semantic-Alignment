"""Experiment 1b, step 3: compare the logprob scores with y, side by side with the old SDSL outputs.

    python experiment-1/experiment_1b/compare.py             # eval set (batches 01-04)
    python experiment-1/experiment_1b/compare.py --role dev  # batch_00, listing only (n = 4)

Scores (higher = more likely misaligned):
  score_a   (a) main: P(No) to "does the patch do what the issue asks ...", mean of K calls
  score_b   (b) secondary: weighted mean of P(not met) over FIX/RULE/STATE/PRES items
  gap       old y_hat: intent gap (pair_disagreement, steps 7-9)
  y1_hat    old verdict: gold_more_aligned = 1, else 0 (binary, so AUROC = balanced accuracy)
Metrics: AUROC with class-stratified bootstrap 95% CI (4000 resamples, seed 0) and average precision,
on each score's own instances and on the instances all four share.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
VERDICT = "alignment_z-ai_glm-5.3_high_problem_only.json"


def auroc(s, y):
    pos = [a for a, b in zip(s, y) if b]
    neg = [a for a, b in zip(s, y) if not b]
    if not pos or not neg:
        return None
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def bootstrap_ci(s, y, n=4000, seed=0):
    rng = random.Random(seed)
    pos = [a for a, b in zip(s, y) if b]
    neg = [a for a, b in zip(s, y) if not b]
    if not pos or not neg:
        return None, None
    d = sorted(auroc([rng.choice(pos) for _ in pos] + [rng.choice(neg) for _ in neg],
                     [1] * len(pos) + [0] * len(neg)) for _ in range(n))
    return d[int(0.025 * n)], d[int(0.975 * n)]


def average_precision(s, y):
    order = sorted(zip(s, y), key=lambda x: (-x[0], x[1]))
    tp, ap, P = 0, 0.0, sum(y)
    for k, (_, l) in enumerate(order, 1):
        if l:
            tp += 1
            ap += tp / k
    return ap / P if P else None


def old_outputs() -> dict[str, dict]:
    out = {}
    for f in sorted((EXP / "intent_analysis").glob("pair_scores_batch_*.csv")):
        for r in csv.DictReader(f.open()):
            if r.get("pair_disagreement"):
                out.setdefault(r["instance_id"], {})["gap"] = float(r["pair_disagreement"])
    for p in (ROOT / "outputs/intent_comparison").glob(f"*/{VERDICT}"):
        d = json.loads(p.read_text())
        v = d.get("verdict") or (d.get("comparison") or {}).get("verdict")
        if v in ("gold_more_aligned", "candidate_more_aligned", "both_aligned"):
            out.setdefault(p.parent.name, {})["y1_hat"] = 1.0 if v == "gold_more_aligned" else 0.0
    return out


def fmt(x, nd=3):
    return "-" if x is None else f"{x:.{nd}f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--role", choices=["dev", "eval"], default="eval")
    args = ap.parse_args(argv)
    rows = [r for r in csv.DictReader((HERE / "scores.csv").open()) if r["role"] == args.role]
    old = old_outputs()
    table = []
    for r in rows:
        o = old.get(r["instance_id"], {})
        table.append({"instance_id": r["instance_id"], "batch": r["batch"], "y": int(r["y"]),
                      "score_a": float(r["score_a"]) if r["score_a"] else None,
                      "sd_a": float(r["sd_a"]) if r["sd_a"] else None,
                      "score_b": float(r["score_b"]) if r["score_b"] else None,
                      "gap": o.get("gap"), "y1_hat": o.get("y1_hat")})

    print(f"{'instance':<28} y  score_a (sd)    score_b  gap    y1_hat")
    for t in sorted(table, key=lambda t: (t["batch"], t["instance_id"])):
        print(f"{t['instance_id']:<28} {t['y']}  {fmt(t['score_a'])} ({fmt(t['sd_a'])})  "
              f"{fmt(t['score_b'])}    {fmt(t['gap'], 2):<5}  {fmt(t['y1_hat'], 0)}")
    sds = [t["sd_a"] for t in table if t["sd_a"] is not None]
    if sds:
        print(f"\nrepeat noise in score_a: mean sd {statistics.mean(sds):.3f}, max sd {max(sds):.3f} (K calls)")
    if args.role == "dev":
        print("\n(dev set: n = 4, no metrics; check that answers parse and scores spread)")
        return 0

    names = ["score_a", "score_b", "gap", "y1_hat"]
    common = [t for t in table if all(t[n] is not None for n in names)]
    out = []
    print(f"\n{'score':<9} {'set':<7} {'n':>3} {'pos/neg':>8} {'AUROC':>6} {'95% CI':>15} {'AP':>6}")
    for n in names:
        for label, subset in (("own", [t for t in table if t[n] is not None]), ("common", common)):
            s, y = [t[n] for t in subset], [t["y"] for t in subset]
            a = auroc(s, y)
            lo, hi = bootstrap_ci(s, y)
            apv = average_precision(s, y)
            print(f"{n:<9} {label:<7} {len(s):>3} {sum(y):>4}/{len(y) - sum(y):<3} {fmt(a):>6} "
                  f"[{fmt(lo)}, {fmt(hi)}] {fmt(apv):>6}")
            out.append({"score": n, "set": label, "n": len(s), "pos": sum(y), "neg": len(y) - sum(y),
                        "auroc": fmt(a, 4), "ci_lo": fmt(lo, 4), "ci_hi": fmt(hi, 4), "ap": fmt(apv, 4)})
    with (HERE / "metrics.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    with (HERE / "joined.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0].keys()))
        w.writeheader()
        w.writerows(table)
    print("\nwrote experiment_1b/metrics.csv and joined.csv")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return 0
    (HERE / "figures").mkdir(exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(12, 4))
    for ax, n in zip(axes, ["score_a", "score_b", "gap"]):
        sub = [t for t in table if t[n] is not None]
        for yv, x0, c in ((0, 0, "tab:blue"), (1, 1, "tab:red")):
            vals = [t[n] for t in sub if t["y"] == yv]
            ax.scatter([x0 + (i % 5 - 2) * 0.04 for i in range(len(vals))], vals, color=c, alpha=0.75)
        ax.set_xticks([0, 1], ["y=0 aligned", "y=1 misaligned"])
        ax.set_xlim(-0.5, 1.5)
        ax.set_title(f"{n}  AUROC {fmt(auroc([t[n] for t in sub], [t['y'] for t in sub]), 2)}  (n={len(sub)})")
        ax.set_ylabel("score (higher = more likely misaligned)")
    fig.tight_layout()
    fig.savefig(HERE / "figures/scores_by_label.png", dpi=150)
    print("wrote experiment_1b/figures/scores_by_label.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
