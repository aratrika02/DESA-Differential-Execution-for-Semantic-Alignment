"""Experiment 4b vs 4c vs 4d on all 48 instances (no LLM).

    python experiment-4d/analysis/plot_4d.py

Reads analysis/scores_4d.csv (run metrics_4d.py first); 4d = Qwen4-35B-A3B spec + DeepSeek grader: 4b = Opus 5.5 spec + DeepSeek grader,
4c = Kimi K2.6 spec + DeepSeek grader (scores.main, rounded to 6 decimals as in metrics_4d.py). A score >= 0.5 is a flag.
Writes to analysis/figures/:
  fig_4b_4c_4d_curves.png    ROC and precision-recall curves; marked point = t = 0.5
  fig_4b_4c_4d_curves_noise.png  the curves plus the 2 grader-noise re-grades of the Opus spec (light blue)
  fig_4b_4c_4d_t05.png       recall, specificity, precision, balanced accuracy, MCC at t = 0.5 (with TP/FP/FN/TN)
Colors: 4b blue (Experiment 4), 4c green, 4d orange.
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
C4B, C4C, C4D = "#2a78d6", "#008a17", "#eb6834"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})
METHODS = (("exp4b", "Exp 4b (Opus spec)", C4B, "s", "-"), ("exp4c", "Exp 4c (Kimi K2.6 spec)", C4C, "o", "--"),
           ("exp4d", "Exp 4d (Qwen4-35B-A3B spec)", C4D, "^", ":"))


def short(iid):
    repo, num = iid.split("__")[1].rsplit("-", 1)
    return f"{repo}-{num}"


def load():
    rows = list(csv.DictReader(open(EXP / "analysis" / "scores_4d.csv")))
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
    a2.text(0.98, base - 0.015, f"chance = {base:.2f} (22 / 48)", color=INK2, fontsize=7.5, va="top", ha="right")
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
    fig.suptitle("Exp 4b vs 4c vs 4d, 48 instances (22 drift, 26 clean); same grader (DeepSeek V4.1 Flash), "
                 "only the spec writer differs; marker = t = 0.5", x=0.06, ha="left", fontweight="bold", fontsize=9.5)
    fig.tight_layout()
    save(fig, "fig_4b_4c_4d_curves.png")


def fig_t05(rows):
    names = ["Recall", "Specificity", "Precision", "Balanced accuracy", "MCC"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    h = 0.25
    for k, (m, lab, col, *_) in enumerate(METHODS):
        (tp, fp, fn, tn), met = counts(rows, m)
        ys = [i + (k - 1) * (h + 0.03) for i in range(len(names))]
        ax.barh(ys, [met[n] for n in names], height=h, color=col, linewidth=0,
                label=f"{lab}   TP {tp} / FP {fp} / FN {fn} / TN {tn}")
        for yy, n in zip(ys, names):
            ax.text(met[n] + 0.01, yy, f"{met[n]:.2f}", va="center", fontsize=8, color=INK2)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.45, -0.38), fontsize=8, ncol=1)
    ax.set_title("Exp 4b vs 4c vs 4d at t = 0.5 (48 instances: 22 drift, 26 clean)", loc="left", fontsize=10)
    fig.tight_layout()
    save(fig, "fig_4b_4c_4d_t05.png")


NOISE = EXP.parent / "experiment-4c" / "grader_noise" / "noise_scores.csv"


def fig_curves_noise(rows):
    """fig_4b_4c_4d_curves.png plus the two grader-noise re-grades of the Opus spec (Exp 4c grader_noise)."""
    noise = {r["instance_id"]: r for r in csv.DictReader(open(NOISE))}
    assert set(noise) == {r["instance_id"] for r in rows}
    for r in rows:
        nr = noise[r["instance_id"]]
        assert int(nr["y"]) == r["y"] and round(float(nr["4b"]), 6) == r["exp4b"], r["instance_id"]
        r["noise1"], r["noise2"] = round(float(nr["noise1"]), 6), round(float(nr["noise2"]), 6)
    y = [r["y"] for r in rows]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.4, 4.6))
    base = sum(y) / len(y)
    a1.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=":")
    a2.axhline(base, color=MUTED, linewidth=1, linestyle=":")
    a2.text(0.98, base - 0.015, f"chance = {base:.2f} (22 / 48)", color=INK2, fontsize=7.5, va="top", ha="right")
    nlab = []
    for k in ("noise1", "noise2"):
        s = [r[k] for r in rows]
        pts = curve(y, s)
        nlab.append(f"{auroc(y, s):.2f}")
        a1.plot([p[0] for p in pts], [p[1] for p in pts], color=C4B, linewidth=1.2, alpha=0.45, zorder=2)
        a2.step([p[3] for p in pts], [p[2] for p in pts], where="post", color=C4B, linewidth=1.2, alpha=0.45, zorder=2)
        tp = sum(v >= T and c == 1 for v, c in zip(s, y)); fp = sum(v >= T and c == 0 for v, c in zip(s, y))
        a1.scatter(fp / (len(y) - sum(y)), tp / sum(y), s=40, marker="s", facecolor="none", edgecolor=C4B,
                   linewidth=1.1, zorder=3)
        a2.scatter(tp / sum(y), tp / (tp + fp), s=40, marker="s", facecolor="none", edgecolor=C4B, linewidth=1.1, zorder=3)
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
    noise_handle = Line2D([], [], color=C4B, linewidth=1.2, alpha=0.45, marker="s", markerfacecolor="none",
                          markersize=5)
    for ax in (a1, a2):
        h, l = ax.get_legend_handles_labels()
        ax.legend(h + [noise_handle], l + [f"Opus spec, 2 re-grades (grader noise)  AUROC {', '.join(nlab)}"],
                  loc="upper left", bbox_to_anchor=(-0.02, -0.16), fontsize=8, handlelength=2.2)
    a1.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="false positive rate (1 − specificity)",
           ylabel="true positive rate (recall)")
    a2.set(xlim=(-0.02, 1.02), ylim=(0.3, 1.03), xlabel="recall", ylabel="precision")
    a1.set_title("ROC", loc="left"); a2.set_title("Precision–recall", loc="left")
    fig.suptitle("Exp 4b vs 4c vs 4d, with grader noise on the Opus spec (2 re-grades, same prompt and grader); "
                 "marker = t = 0.5", x=0.06, ha="left", fontweight="bold", fontsize=9.5)
    fig.tight_layout()
    save(fig, "fig_4b_4c_4d_curves_noise.png")


def main():
    rows = load()
    fig_curves(rows)
    fig_t05(rows)
    fig_curves_noise(rows)


if __name__ == "__main__":
    main()
