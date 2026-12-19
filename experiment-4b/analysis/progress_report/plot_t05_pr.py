"""Experiment 4b vs Experiment 3b at t = 0.5 on all 48 instances (no LLM).

    python experiment-4b/analysis/plot_t05_4b.py

Reads analysis/scores_4b.csv (run metrics_4b.py first): 4b = DeepSeek grader scores.main,
3b = R(P) at lambda 0.15. A score >= 0.5 is a flag. Writes to analysis/figures/:
  fig_t05_metrics.png        recall, specificity, precision, balanced accuracy, MCC (with TP/FP/FN/TN)
  fig_t05_wrong_calls.png    every instance that either method gets wrong, with both scores
  fig_t05_scores.png         per-instance score, 3b -> 4b, drift and clean instances in separate panels
Colors follow earlier figures: Experiment 4 blue, Experiment 3b orange.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

EXP = Path(__file__).resolve().parents[2]
OUT = EXP / "analysis" / "figures" / "progress_report"
T = 0.5

SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#a3a29c", "#e4e3df"
C4B, C3B = "#2a78d6", "#eb6834"          # Experiment 4 blue, Experiment 3b orange (as in earlier figures)
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})
METHODS = (("exp3b", "Hypothesis model", C3B, "o"), ("deepseek", "Specification model", C4B, "s"))


def short(iid: str) -> str:
    repo, num = iid.split("__")[1].rsplit("-", 1)
    return f"{repo}-{num}"


def load() -> list[dict]:
    rows = list(csv.DictReader(open(EXP / "analysis" / "scores_4b.csv")))
    for r in rows:
        r["y"] = int(r["y"])
        for m, *_ in METHODS:
            r[m] = float(r[m])
    assert len(rows) == 48 and all(r["deepseek"] is not None for r in rows)
    return rows


def counts(rows, m):
    tp = sum(r[m] >= T and r["y"] == 1 for r in rows); fp = sum(r[m] >= T and r["y"] == 0 for r in rows)
    fn = sum(r[m] < T and r["y"] == 1 for r in rows); tn = sum(r[m] < T and r["y"] == 0 for r in rows)
    rec, spec, prec = tp / (tp + fn), tn / (tn + fp), tp / (tp + fp)
    mcc = (tp * tn - fp * fn) / math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return (tp, fp, fn, tn), {"Recall": rec, "Specificity": spec, "Precision": prec,
                              "Balanced accuracy": (rec + spec) / 2, "MCC": mcc}


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", OUT / name)


def fig_metrics(rows):
    names = ["Recall", "Specificity", "Precision", "Balanced accuracy", "MCC"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    h = 0.36
    for k, (m, lab, col, _) in enumerate(METHODS):
        (tp, fp, fn, tn), met = counts(rows, m)
        ys = [i + (k - 0.5) * (h + 0.04) for i in range(len(names))]
        ax.barh(ys, [met[n] for n in names], height=h, color=col, linewidth=0,
                label=f"{lab}   TP {tp} · FP {fp} · FN {fn} · TN {tn}")
        for y, n in zip(ys, names):
            ax.text(met[n] + 0.01, y, f"{met[n]:.2f}", va="center", ha="left", fontsize=8, color=INK2)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    ax.set_title("Hypothesis vs specification model at t = 0.5 (48 patches: 22 drift, 26 clean)", loc="left")
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.1), ncol=1, fontsize=8.5, handlelength=1.2)
    save(fig, "fig_t05_metrics.png")


def fig_wrong(rows):
    wrong = [r for r in rows if any((r[m] >= T) != (r["y"] == 1) for m, *_ in METHODS)]
    wrong.sort(key=lambda r: (-r["y"], r["group"], -r["exp3b"]))
    fig, ax = plt.subplots(figsize=(6.4, 0.42 * len(wrong) + 1.3))
    for i, r in enumerate(wrong):
        ax.plot([r["exp3b"], r["deepseek"]], [i, i], color=GRID, linewidth=2, zorder=1)
        same = abs(r["exp3b"] - r["deepseek"]) < 0.03      # equal scores: draw the two marks one above the other
        for k, (m, lab, col, mk) in enumerate(METHODS):
            bad = (r[m] >= T) != (r["y"] == 1)
            ax.scatter(r[m], i + ((k - 0.5) * 0.36 if same else 0), s=64, marker=mk,
                       color=col if bad else SURFACE, edgecolor=col, linewidth=1.6, zorder=3)
    labels = [f"{short(r['instance_id'])}  ({'drift' if r['y'] else 'clean'}, "
              f"{'earlier set' if r['group'] == 'shared31' else 'new'})" for r in wrong]
    ax.set_yticks(range(len(wrong)), labels)
    ax.invert_yaxis()
    ax.axvline(T, color=MUTED, linewidth=1, linestyle=":", zorder=0)
    ax.text(T + 0.01, 0.5, "t = 0.5", color=INK2, fontsize=8, va="center")
    ax.set_xlim(-0.03, 1.03)
    ax.set_xlabel("score (flag if ≥ 0.5)")
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    ax.set_title("Instances either method gets wrong at t = 0.5", loc="left")
    handles = [Line2D([], [], marker=mk, color=col, markeredgecolor=col, linestyle="", markersize=7, label=lab)
               for _, lab, col, mk in METHODS]
    handles += [Line2D([], [], marker="o", color=SURFACE, markeredgecolor=INK2, linestyle="", markersize=7,
                       label="hollow = correct call")]
    handles[0].set_label("Hypothesis model (filled = wrong call)")
    handles[1].set_label("Specification model (filled = wrong call)")
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.4, -0.16), ncol=3, fontsize=8,
              handletextpad=0.3, columnspacing=1.2)
    save(fig, "fig_t05_wrong_calls.png")


def fig_scores(rows):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 4.0), sharey=True)
    for ax, y, title in ((axes[0], 1, "Drift (y = 1), 22"), (axes[1], 0, "Clean (y = 0), 26")):
        sub = [r for r in rows if r["y"] == y]
        for j, r in enumerate(sub):
            d = (j / max(1, len(sub) - 1) - 0.5) * 0.5        # horizontal spread so points and lines do not stack
            ax.plot([0 + d, 1 + d], [r["exp3b"], r["deepseek"]], color=MUTED, linewidth=0.8, alpha=0.6, zorder=1)
            for x, (m, lab, col, mk) in enumerate(METHODS):
                ax.scatter(x + d, r[m], s=20, marker=mk, color=col, edgecolor=SURFACE, linewidth=0.5, zorder=3)
        ax.axhline(T, color=INK2, linewidth=1, linestyle=":", zorder=0)
        ax.set_xticks([0, 1], [lab for _, lab, *_ in METHODS])
        ax.set_xlim(-0.45, 1.45)
        ax.set_ylim(-0.04, 1.04)
        ax.grid(axis="x", visible=False)
        ax.tick_params(axis="x", length=0)
        ax.set_title(title, loc="left", fontsize=10)
        wrong = {m: sum((r[m] >= T) != (y == 1) for r in sub) for m, *_ in METHODS}
        what = "missed" if y == 1 else "false alarms"
        ax.text(0.5, -0.17, f"{what}: hypothesis {wrong['exp3b']}, specification {wrong['deepseek']}",
                transform=ax.transAxes, ha="center", fontsize=8, color=INK2)
    axes[0].set_ylabel("score")
    axes[1].text(1.45, T + 0.012, "t = 0.5", color=INK2, fontsize=8, ha="right", va="bottom")
    fig.suptitle("Score per patch: hypothesis model vs specification model (48 patches)", x=0.06, ha="left",
                 fontweight="bold", fontsize=11)
    fig.tight_layout()
    save(fig, "fig_t05_scores.png")


def main():
    rows = load()
    fig_metrics(rows)
    fig_wrong(rows)
    fig_scores(rows)


if __name__ == "__main__":
    main()
