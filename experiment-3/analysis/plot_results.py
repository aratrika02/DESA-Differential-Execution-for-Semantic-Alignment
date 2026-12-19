"""Experiment 3 figures (all 31 instances: dev batch_00 + eval batch_01-06).

    python experiment-3/analysis/plot_results.py
Writes PNGs to experiment-3/analysis/figures/.

y labels: Astra labels (experiment-1 and experiment-2 llm_labels.csv); batch_00
and django__django-14349 use the labels recorded in the experiment-3 README
(hand label = Astra label for all of them).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
OUT = EXP / "analysis" / "figures"
A, B = EXP / "outputs" / "stage_a", EXP / "outputs" / "stage_b"

# reference palette (light): surfaces, ink, categorical slots, status
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
GOOD, CRITICAL, NEUTRAL = "#0ca30c", "#d03b3b", "#a3a29c"
THRESHOLDS = (0.1, 0.5)

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})


def header(ax, title, sub, pad=30):
    ax.set_title(title, pad=pad, loc="left")
    ax.text(0, 1.0 + 0.012, sub, transform=ax.transAxes, color=INK2, fontsize=8, va="bottom", linespacing=1.3)


def load():
    y = {}
    for f in ("experiment-1/ground_truth_labelling/llm_labels.csv",
              "experiment-2/ground_truth_labelling/llm_labels.csv"):
        for r in csv.DictReader(open(ROOT / f)):
            y.setdefault(r["instance_id"], int(r["llm_label"]))
    y.update({"django__django-12663": 1, "django__django-13406": 1, "django__django-14349": 0})
    rows = []
    for b in range(7):
        for iid in (EXP / "exp_population" / "batches" / f"batch_0{b}.txt").read_text().split():
            upd = json.loads((A / iid / "hypotheses_updated.json").read_text())
            sb = json.loads((B / iid / "stage_b_output_no_obligations.json").read_text())
            rows.append({"id": iid, "short": iid.split("__")[1].replace("django-", "dj-").replace("sphinx-", "sx-"),
                         "set": "dev" if b == 0 else "eval", "y": y[iid], "risk": round(sb["risk"], 6),
                         "hyps": upd["hypotheses"], "judg": {h["id"]: h["judgment"] for h in sb["hypotheses"]}})
    return rows


def fig1_priors(rows):
    rs = sorted(rows, key=lambda r: (-len(r["hyps"]), -max(h["prior"] for h in r["hyps"])))
    fig, ax = plt.subplots(figsize=(7.2, 7.6))
    ax.grid(axis="y", visible=False)
    for i, r in enumerate(rs):
        left = 0
        for k, h in enumerate(r["hyps"]):
            ax.barh(i, h["prior"] - 0.006, left=left + 0.003, height=0.72, color=SERIES[k], linewidth=0)
            left += h["prior"]
    ax.set_yticks(range(len(rs)), [f"{r['short']}  (K={len(r['hyps'])})" for r in rs], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("Prior probability")
    ax.set_ylabel("Instance")
    ax.set_title("Prior probabilities of hypotheses")
    ax.legend(handles=[Patch(color=SERIES[k], label=f"H{k + 1}") for k in range(4)],
              loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=4)
    fig.tight_layout()
    fig.savefig(OUT / "fig1_hypothesis_priors.png", dpi=200)
    plt.close(fig)


def fig2_update(rows):
    data = []
    for r in rows:
        if len(r["hyps"]) > 1:
            top = max(r["hyps"], key=lambda h: h["prior"])
            data.append((r["short"], top["prior"], top["posterior"]))
    data.sort(key=lambda x: x[2] - x[1])
    fig, ax = plt.subplots(figsize=(7.2, 5.6))
    for i, (s, p0, p1) in enumerate(data):
        ax.plot([p0, p1], [i, i], color=SERIES[0], linewidth=2, solid_capstyle="round", zorder=1)
        ax.scatter([p0], [i], s=42, facecolor=SURFACE, edgecolor=SERIES[0], linewidth=1.6, zorder=2)
        ax.scatter([p1], [i], s=42, color=SERIES[0], edgecolor=SURFACE, linewidth=1.2, zorder=3)
    ax.set_yticks(range(len(data)), [d[0] for d in data], fontsize=7.5)
    ax.set_xlim(0.3, 1.02)
    ax.set_xlabel("Probability of the highest-prior hypothesis")
    ax.set_ylabel("Instance (K ≥ 2)")
    ax.set_title("Prior vs posterior of the highest-prior hypothesis")
    ax.legend(handles=[plt.Line2D([], [], marker="o", color=SERIES[0], markerfacecolor=SURFACE, linestyle="", label="prior"),
                       plt.Line2D([], [], marker="o", color=SERIES[0], linestyle="", label="posterior")],
              loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_belief_update.png", dpi=200)
    plt.close(fig)


def fig3_verdicts(rows):
    rs = sorted(rows, key=lambda r: (r["risk"], r["y"]))
    fig, ax = plt.subplots(figsize=(7.2, 7.6))
    ax.grid(axis="y", visible=False)
    for i, r in enumerate(rs):
        left = 0
        for h in sorted(r["hyps"], key=lambda h: r["judg"][h["id"]] != "VIOLATED"):
            c = CRITICAL if r["judg"][h["id"]] == "VIOLATED" else GOOD
            ax.barh(i, max(h["posterior"] - 0.006, 0.002), left=left + 0.003, height=0.72, color=c, linewidth=0)
            left += h["posterior"]
        ax.text(1.03, i, f"{r['risk']:.2f}", va="center", fontsize=7.5, color=INK)
        ax.text(1.16, i, "drift" if r["y"] else "aligned", va="center", fontsize=7.5,
                color=INK if r["y"] else INK2, fontweight="bold" if r["y"] else "normal")
    ax.set_yticks(range(len(rs)), [f"{r['short']}{' *' if r['set'] == 'dev' else ''}" for r in rs], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("Posterior probability mass, by Stage B verdict")
    ax.text(1.03, -1.2, "R(P)", fontsize=8, color=INK2, fontweight="bold")
    ax.text(1.16, -1.2, "label y", fontsize=8, color=INK2, fontweight="bold")
    header(ax, "3. From Stage A beliefs to Stage B verdicts",
           "Each bar = one instance's hypotheses, sized by posterior probability.\n"
           "R(P) = probability mass of the hypotheses the patch violates (red).   * dev set", pad=40)
    ax.legend(handles=[Patch(color=GOOD, label="SATISFIED"), Patch(color=CRITICAL, label="VIOLATED")],
              loc="upper center", bbox_to_anchor=(0.5, -0.06), ncol=2)
    fig.subplots_adjust(left=0.2, right=0.8, top=0.9, bottom=0.1)
    fig.savefig(OUT / "fig3_stage_a_to_stage_b.png", dpi=200)
    plt.close(fig)


def confusion(rows, t):
    tp = sum(r["risk"] >= t and r["y"] == 1 for r in rows)
    fp = sum(r["risk"] >= t and r["y"] == 0 for r in rows)
    fn = sum(r["risk"] < t and r["y"] == 1 for r in rows)
    tn = sum(r["risk"] < t and r["y"] == 0 for r in rows)
    return tp, fp, fn, tn


def curves(rows):
    pos = sum(r["y"] for r in rows)
    neg = len(rows) - pos
    ts = sorted({r["risk"] for r in rows}, reverse=True)
    roc, pr = [(0.0, 0.0)], []
    for t in ts:
        tp, fp, fn, tn = confusion(rows, t)
        roc.append((fp / neg, tp / pos))
        pr.append((tp / pos, tp / (tp + fp)))
    roc.append((1.0, 1.0))
    auc = sum((x2 - x1) * (y1 + y2) / 2 for (x1, y1), (x2, y2) in zip(roc, roc[1:]))
    return roc, pr, auc, pos, neg


def fig4(rows):
    roc, pr, auc, pos, neg = curves(rows)
    marks = (("o", "t = 0.1"), ("s", "t = 0.5"))
    # ROC
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    ax.plot(*zip(*roc), color=SERIES[0], linewidth=2)
    for t, (mk, lab) in zip(THRESHOLDS, marks):
        tp, fp, fn, tn = confusion(rows, t)
        ax.scatter(fp / neg, tp / pos, s=60, marker=mk, color=SERIES[1], edgecolor=SURFACE, zorder=3, label=lab)
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_title(f"ROC curve (AUROC = {auc:.2f})")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "fig4a_roc.png", dpi=200)
    plt.close(fig)
    # PR
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot(*zip(*([(0, pr[0][1])] + pr)), color=SERIES[0], linewidth=2, drawstyle="steps-post")
    for t, (mk, lab) in zip(THRESHOLDS, marks):
        tp, fp, fn, tn = confusion(rows, t)
        ax.scatter(tp / pos, tp / (tp + fp), s=60, marker=mk, color=SERIES[1], edgecolor=SURFACE, zorder=3, label=lab)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(0.5, 1.02)
    ax.set_title("Precision-recall curve")
    ax.legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(OUT / "fig4b_precision_recall.png", dpi=200)
    plt.close(fig)
    # threshold curve
    grid = [i / 100 for i in range(0, 101)]
    prec, rec, f1 = [], [], []
    for t in grid:
        tp, fp, fn, tn = confusion(rows, t)
        p = tp / (tp + fp) if tp + fp else float("nan")
        rc = tp / pos
        prec.append(p)
        rec.append(rc)
        f1.append(2 * p * rc / (p + rc) if tp else float("nan"))
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    for vals, lab, c in ((prec, "precision", SERIES[0]), (rec, "recall", SERIES[1]), (f1, "F1", SERIES[2])):
        ax.plot(grid, vals, color=c, linewidth=2, drawstyle="steps-post", label=lab)
    ax.set_xlabel("Threshold t")
    ax.set_ylabel("Metric value")
    ax.set_xlim(0, 1)
    ax.set_ylim(0.5, 1.02)
    ax.set_title("Precision, recall and F1 vs threshold")
    ax.legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(OUT / "fig4c_threshold_curve.png", dpi=200)
    plt.close(fig)
    # confusion matrices
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.6))
    ramp = ["#cde2fb", "#9ec5f4", "#5598e7", "#256abf", "#104281"]
    for ax, t in zip(axes, THRESHOLDS):
        tp, fp, fn, tn = confusion(rows, t)
        cells = [[tn, fp], [fn, tp]]
        top = max(max(c) for c in cells)
        for i in range(2):
            for j in range(2):
                v = cells[i][j]
                k = min(len(ramp) - 1, int(v / top * (len(ramp) - 1)))
                ax.add_patch(plt.Rectangle((j + 0.02, 1 - i + 0.02), 0.96, 0.96, color=ramp[k], linewidth=0))
                ax.text(j + 0.5, 1 - i + 0.5, str(v), ha="center", va="center", fontsize=16, fontweight="bold",
                        color="#ffffff" if k >= 3 else INK)
        ax.set_xlim(0, 2)
        ax.set_ylim(0, 2)
        ax.set_xticks([0.5, 1.5], ["0", "1"])
        ax.set_yticks([1.5, 0.5], ["0", "1"])
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Actual (y)")
        ax.tick_params(length=0)
        ax.grid(False)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(f"Confusion matrix (t = {t})")
    fig.tight_layout()
    fig.savefig(OUT / "fig4d_confusion_matrices.png", dpi=200)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load()
    fig1_priors(rows)
    fig2_update(rows)
    fig3_verdicts(rows)
    fig4(rows)
    print("wrote", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
