"""Experiment 4b vs Experiment 4c on all 48 instances (no LLM).

    python experiment-4c/analysis/plot_4c.py

Reads analysis/scores_4c.csv (run metrics_4c.py first): 4b = Opus 5.5 spec + DeepSeek grader,
4c = Kimi K2.6 spec + DeepSeek grader (scores.main, rounded to 6 decimals as in metrics_4c.py). A score >= 0.5 is a flag.
Writes to analysis/figures/:
  fig_4b_vs_4c_curves.png    ROC and precision-recall curves; marked point = t = 0.5
  fig_4b_vs_4c_t05.png       recall, specificity, precision, balanced accuracy, MCC at t = 0.5 (with TP/FP/FN/TN)
  fig_4b_vs_4c_scatter.png   per-instance score, 4b (x) vs 4c (y); instances wrong in either run are named
Style and helpers as experiment-4b/analysis (Experiment 4 blue for 4b); 4c green.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

EXP = Path(__file__).resolve().parents[1]
OUT = EXP / "analysis" / "figures"
T = 0.5
SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#a3a29c", "#e4e3df"
C4B, C4C = "#2a78d6", "#008a17"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})
METHODS = (("exp4b", "Exp 4b (Opus spec)", C4B, "s", "-"), ("exp4c", "Exp 4c (Kimi K2.6 spec)", C4C, "o", "--"))


def short(iid):
    repo, num = iid.split("__")[1].rsplit("-", 1)
    return f"{repo}-{num}"


def load():
    rows = list(csv.DictReader(open(EXP / "analysis" / "scores_4c.csv")))
    for r in rows:
        r["y"] = int(r["y"])
        for m, *_ in METHODS:
            r[m] = round(float(r[m]), 6)
    assert len(rows) == 48
    return rows


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", OUT / name)


def curve(y, s):
    pos, neg = sum(y), len(y) - sum(y)
    pts = [(0.0, 0.0, 1.0, 0.0)]
    for t in sorted(set(s), reverse=True):
        tp = sum(v >= t and c == 1 for v, c in zip(s, y)); fp = sum(v >= t and c == 0 for v, c in zip(s, y))
        pts.append((fp / neg, tp / pos, tp / (tp + fp), tp / pos))
    return pts


def auroc(y, s):
    pos = [v for v, c in zip(s, y) if c == 1]; neg = [v for v, c in zip(s, y) if c == 0]
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def counts(rows, m):
    tp = sum(r[m] >= T and r["y"] == 1 for r in rows); fp = sum(r[m] >= T and r["y"] == 0 for r in rows)
    fn = sum(r[m] < T and r["y"] == 1 for r in rows); tn = sum(r[m] < T and r["y"] == 0 for r in rows)
    rec, spec, prec = tp / (tp + fn), tn / (tn + fp), tp / (tp + fp)
    mcc = (tp * tn - fp * fn) / math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return (tp, fp, fn, tn), {"Recall": rec, "Specificity": spec, "Precision": prec,
                              "Balanced accuracy": (rec + spec) / 2, "MCC": mcc}


def fig_curves(rows):
    y = [r["y"] for r in rows]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.4, 4.0))
    base = sum(y) / len(y)
    a1.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=":")
    a2.axhline(base, color=MUTED, linewidth=1, linestyle=":")
    a2.text(0.02, base - 0.015, f"chance = {base:.2f} (22 / 48)", color=INK2, fontsize=7.5, va="top")
    for m, lab, col, mk, ls in METHODS:
        s = [r[m] for r in rows]
        pts = curve(y, s)
        auc = auroc(y, s)
        ap = sum((r - r0) * p for (_, _, _, r0), (_, _, p, r) in zip(pts, pts[1:]))
        a1.plot([p[0] for p in pts], [p[1] for p in pts], color=col, linewidth=2, linestyle=ls, label=f"{lab}  AUROC {auc:.2f}")
        a2.step([p[3] for p in pts], [p[2] for p in pts], where="post", color=col, linewidth=2, linestyle=ls,
                label=f"{lab}  AP {ap:.2f}")
        (tp, fp, fn, tn), _ = counts(rows, m)
        fpr, tpr, prec = fp / (fp + tn), tp / (tp + fn), tp / (tp + fp)
        a1.scatter(fpr, tpr, s=70, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=4)
        a2.scatter(tpr, prec, s=70, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=4)
        print(f"{lab}: AUROC {auc:.3f}  AP {ap:.3f}  t=0.5: FPR {fpr:.2f} TPR {tpr:.2f} precision {prec:.2f}")
    a1.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="false positive rate (1 − specificity)",
           ylabel="true positive rate (recall)")
    a2.set(xlim=(-0.02, 1.02), ylim=(0.3, 1.03), xlabel="recall", ylabel="precision")
    a1.set_title("ROC", loc="left"); a2.set_title("Precision–recall", loc="left")
    a1.legend(loc="lower right", fontsize=8.5, handlelength=2.2)
    a2.legend(loc="lower left", fontsize=8.5, handlelength=2.2)
    fig.suptitle("Exp 4b vs Exp 4c, 48 instances (22 drift, 26 clean); same grader (DeepSeek V4.1 Flash), "
                 "only the spec writer differs; marker = t = 0.5", x=0.06, ha="left", fontweight="bold", fontsize=9.5)
    fig.tight_layout()
    save(fig, "fig_4b_vs_4c_curves.png")


def fig_t05(rows):
    names = ["Recall", "Specificity", "Precision", "Balanced accuracy", "MCC"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    h = 0.36
    for k, (m, lab, col, *_) in enumerate(METHODS):
        (tp, fp, fn, tn), met = counts(rows, m)
        ys = [i + (k - 0.5) * (h + 0.04) for i in range(len(names))]
        ax.barh(ys, [met[n] for n in names], height=h, color=col, linewidth=0,
                label=f"{lab}   TP {tp} / FP {fp} / FN {fn} / TN {tn}")
        for yy, n in zip(ys, names):
            ax.text(met[n] + 0.01, yy, f"{met[n]:.2f}", va="center", fontsize=8, color=INK2)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.45, -0.38), fontsize=8, ncol=1)
    ax.set_title("Exp 4b vs Exp 4c at t = 0.5 (48 instances: 22 drift, 26 clean)", loc="left", fontsize=10)
    fig.tight_layout()
    save(fig, "fig_4b_vs_4c_t05.png")


LABEL_AT = {  # hand-placed name labels (x, y, alignment) so none overlap; instances wrong at t = 0.5 in either run
    "xarray-6721": (0.30, 1.11, "left"), "django-13821": (0.30, 1.06, "left"), "django-14787": (0.30, 0.94, "left"),
    "django-14559": (0.70, 1.11, "left"), "django-13551": (0.58, 0.47, "left"), "xarray-6938": (0.58, 0.33, "left"),
    "sphinx-7985": (0.62, 0.26, "right"), "django-11728": (0.62, 0.15, "right"),
    "django-15973": (1.06, 0.14, "left"), "sphinx-7910": (1.06, 0.03, "left"),
}


def fig_scatter(rows):
    fig, ax = plt.subplots(figsize=(6.6, 5.2))
    ax.axvline(T, color=MUTED, linewidth=1, linestyle=":"); ax.axhline(T, color=MUTED, linewidth=1, linestyle=":")
    ax.plot([0, 1], [0, 1], color=GRID, linewidth=1)
    groups = Counter((r["exp4b"], r["exp4c"], r["y"]) for r in rows)
    mixed = {(x, yv) for (x, yv, _) in groups if (x, yv, 0) in groups and (x, yv, 1) in groups}
    pos = {}
    for (x, yv, y), n in groups.items():
        dy = (0.025 if y == 1 else -0.025) if (x, yv) in mixed else 0.0   # drift and clean at one point: one above the other
        pos[(x, yv, y)] = (x, yv + dy)
        ax.scatter(x, yv + dy, s=36 + 22 * (n - 1), marker="o", zorder=3,
                   facecolor=INK if y == 1 else SURFACE, edgecolor=INK, linewidth=1.1)
        if n > 1:
            ax.text(x + 0.035, yv + dy - 0.045, f"×{n}", fontsize=7, color=INK2)
    for r in rows:
        name = short(r["instance_id"])
        wrong = (r["exp4b"] >= T) != (r["y"] == 1) or (r["exp4c"] >= T) != (r["y"] == 1)
        if not wrong:
            continue
        tx, ty, ha = LABEL_AT[name]
        ax.annotate(name, pos[(r["exp4b"], r["exp4c"], r["y"])], xytext=(tx, ty), fontsize=7, color=INK2, ha=ha,
                    va="center", arrowprops=dict(arrowstyle="-", color=MUTED, linewidth=0.6, shrinkA=1, shrinkB=4))
    ax.set(xlim=(-0.05, 1.32), ylim=(-0.05, 1.15), xlabel="Exp 4b score (Opus spec)", ylabel="Exp 4c score (Kimi K2.6 spec)")
    ax.set_xticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.spines["bottom"].set_bounds(0, 1)
    ax.legend(handles=[Line2D([], [], marker="o", linestyle="", markerfacecolor=INK, markeredgecolor=INK, label="drift (y = 1)"),
                       Line2D([], [], marker="o", linestyle="", markerfacecolor=SURFACE, markeredgecolor=INK, label="clean (y = 0)")],
              loc="center right", fontsize=8)
    ax.set_title("Score per instance, Exp 4b vs Exp 4c (48 instances)", loc="left", fontsize=10)
    ax.text(0.0, -0.15, "Dotted lines: t = 0.5. Named: instances wrong at t = 0.5 in either run. ×n: n instances at the "
            "same point;\ndrift and clean instances at the same point are drawn one above the other (x unchanged).",
            transform=ax.transAxes, fontsize=7, color=INK2, va="top")
    fig.tight_layout()
    save(fig, "fig_4b_vs_4c_scatter.png")


def main():
    rows = load()
    fig_curves(rows)
    fig_t05(rows)
    fig_scatter(rows)


if __name__ == "__main__":
    main()
