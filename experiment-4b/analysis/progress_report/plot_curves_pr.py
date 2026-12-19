"""Experiment 4b vs Experiment 3b: ROC and precision-recall curves on all 48 instances (no LLM).

    python experiment-4b/analysis/plot_curves_4b.py

Reads analysis/scores_4b.csv (run metrics_4b.py first): 4b = DeepSeek grader scores.main,
3b = R(P) at lambda 0.15; scores rounded to 6 decimals (as in metrics_4b.py). One curve point per distinct
score (tied scores move together). Average precision = sum over thresholds of (recall gain) x precision,
as in experiment-4/analysis/plot_graders.py. The marked point on each curve is t = 0.5 (score >= 0.5 is a flag).
Writes analysis/figures/fig_curves_roc_pr.png.
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from plot_t05_pr import C3B, C4B, INK2, MUTED, SURFACE, T, load, save  # noqa: E402  (same style and data)

METHODS = (("exp3b", "Hypothesis", C3B, "o", "--"), ("deepseek", "Specification", C4B, "s", "-"))


def curve(y, s):
    """Points (fpr, tpr, precision, recall) for every threshold at a distinct score, highest first."""
    pos, neg = sum(y), len(y) - sum(y)
    pts = [(0.0, 0.0, 1.0, 0.0)]
    for t in sorted(set(s), reverse=True):
        tp = sum(v >= t and c == 1 for v, c in zip(s, y)); fp = sum(v >= t and c == 0 for v, c in zip(s, y))
        pts.append((fp / neg, tp / pos, tp / (tp + fp), tp / pos))
    return pts


def auroc(y, s):
    pos = [v for v, c in zip(s, y) if c == 1]; neg = [v for v, c in zip(s, y) if c == 0]
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def avg_precision(pts):
    return sum((r - r0) * p for (_, _, _, r0), (_, _, p, r) in zip(pts, pts[1:]))


def main():
    rows = load()
    y = [r["y"] for r in rows]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.4, 4.0))
    base = sum(y) / len(y)
    a1.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=":")
    a2.axhline(base, color=MUTED, linewidth=1, linestyle=":")
    a2.text(0.02, base - 0.015, f"chance = {base:.2f} (22 / 48)", color=INK2, fontsize=7.5, va="top")
    for m, lab, col, mk, ls in METHODS:
        s = [round(r[m], 6) for r in rows]
        pts = curve(y, s)
        auc, ap = auroc(y, s), avg_precision(pts)
        a1.plot([p[0] for p in pts], [p[1] for p in pts], color=col, linewidth=2, linestyle=ls,
                label=f"{lab}  AUROC {auc:.2f}", drawstyle="default")
        a2.step([p[3] for p in pts], [p[2] for p in pts], where="post", color=col, linewidth=2, linestyle=ls,
                label=f"{lab}  AP {ap:.2f}")
        tp = sum(v >= T and c == 1 for v, c in zip(s, y)); fp = sum(v >= T and c == 0 for v, c in zip(s, y))
        fpr, tpr, prec = fp / (len(y) - sum(y)), tp / sum(y), tp / (tp + fp)
        a1.scatter(fpr, tpr, s=70, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=4)
        a2.scatter(tpr, prec, s=70, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=4)
        print(f"{lab}: AUROC {auc:.3f}  AP {ap:.3f}  t=0.5 point: FPR {fpr:.2f} TPR {tpr:.2f} precision {prec:.2f}")
    a1.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="false positive rate (1 − specificity)",
           ylabel="true positive rate (recall)")
    a2.set(xlim=(-0.02, 1.02), ylim=(0.3, 1.03), xlabel="recall", ylabel="precision")
    a1.set_title("ROC", loc="left"); a2.set_title("Precision–recall", loc="left")
    for ax in (a1, a2):
        ax.set_aspect("auto")
        ax.legend(loc="lower right" if ax is a1 else "lower left", fontsize=8.5, handlelength=2.2)
    fig.suptitle("Hypothesis vs specification model, 48 patches; markers at threshold 0.5", x=0.06, ha="left",
                 fontweight="bold", fontsize=11)
    fig.tight_layout()
    save(fig, "fig_curves_roc_pr.png")


if __name__ == "__main__":
    main()
