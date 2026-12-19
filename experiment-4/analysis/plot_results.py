"""Experiment 4 figures, plus comparisons with Experiments 3 and 1.

    python experiment-4/analysis/plot_results.py                    # Opus grader (main) -> figures/
    python experiment-4/analysis/plot_results.py --grader deepseek  # -> figures/deepseek/
    python experiment-4/analysis/plot_results.py --grader glm       # -> figures/glm/
Writes PNGs to experiment-4/analysis/figures/. Same style as experiment-3/analysis/plot_results.py.

y: Astra labels (experiment-1 and experiment-2 llm_labels.csv) with the batch_00 / 14349 labels
from the Experiment 3 README (same as Experiment 3; Experiment 1's joined.csv / y1hat.csv agree).
Scores: Experiment 4 main = max over p_violated (POST, INV) and p_unrequested_harm (uncovered
behaviors); Experiment 3 R(P) rounded to 6 decimals (float ties); Experiment 1 y_hat = intent gap
(pair_disagreement, 17 instances) and y1_hat = verdict judge (binary).
"""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
OUT = EXP / "analysis" / "figures"
GRADERS = {"opus": ("grades.json", "Opus 5.5"),
           "deepseek": ("dev_versions/grades_deepseek.json", "DeepSeek V4.1 Flash"),
           "glm": ("dev_versions/grades_glm.json", "GLM 5.3")}
GRADER = "opus"   # set by --grader; other graders write to figures/<grader>/


def T(title):
    """Title, with the grader named when it is not the main (Opus) grader."""
    return title if GRADER == "opus" else f"{title} · {GRADERS[GRADER][1]} grader"


def EXP4():
    return "Exp 4 main score" if GRADER == "opus" else f"Exp 4 ({GRADERS[GRADER][1]} grader)"

SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
GOOD, CRITICAL, NEUTRAL = "#0ca30c", "#d03b3b", "#a3a29c"
THRESHOLDS = (0.1, 0.5)
C4, C3, C1 = SERIES[0], SERIES[1], SERIES[2]   # Experiment 4, 3, 1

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


def short(iid):
    return iid.split("__")[1].replace("django-", "dj-").replace("sphinx-", "sx-")


def load():
    y = {}
    for f in ("experiment-1/ground_truth_labelling/llm_labels.csv", "experiment-2/ground_truth_labelling/llm_labels.csv"):
        for r in csv.DictReader(open(ROOT / f)):
            y.setdefault(r["instance_id"], int(r["llm_label"]))
    y.update({"django__django-12663": 1, "django__django-13406": 1, "django__django-14349": 0})
    e1 = {r["instance_id"]: float(r["yhat"]) for r in csv.DictReader(open(ROOT / "experiment-1/y_vs_yhat/joined.csv"))}
    e1v = {r["instance_id"]: int(r["y1_hat"]) for r in csv.DictReader(open(ROOT / "experiment-1/y_vs_yhat/y1hat.csv"))
           if r["y1_hat"] in ("0", "1")}
    rows = []
    for b in range(7):
        for iid in (EXP / "exp_population" / "batches" / f"batch_0{b}.txt").read_text().split():
            g = json.loads((EXP / "outputs" / "part_b" / iid / GRADERS[GRADER][0]).read_text())
            spec = json.loads((EXP / "outputs" / "part_a" / iid / "issue_spec.json").read_text())
            r3 = json.loads((ROOT / "experiment-3/outputs/stage_b" / iid / "stage_b_output_no_obligations.json").read_text())
            s = g["scores"]
            rows.append({"id": iid, "short": short(iid), "set": "dev" if b == 0 else "eval", "y": y[iid],
                         "main": s["main"], "fix": s["fix"], "pres": s["preservation"], "side": s["side_effects"],
                         "exp3": round(r3["risk"], 6), "exp1": e1.get(iid), "exp1v": e1v.get(iid),
                         "n": {k: len(spec[k]) for k in ("preconditions", "postconditions", "invariants")}})
    return rows


def confusion(rows, t, key="main"):
    tp = sum(r[key] >= t and r["y"] == 1 for r in rows)
    fp = sum(r[key] >= t and r["y"] == 0 for r in rows)
    fn = sum(r[key] < t and r["y"] == 1 for r in rows)
    tn = sum(r[key] < t and r["y"] == 0 for r in rows)
    return tp, fp, fn, tn


def curves(rows, key="main"):
    pos = sum(r["y"] for r in rows)
    neg = len(rows) - pos
    ts = sorted({r[key] for r in rows}, reverse=True)
    roc, pr = [(0.0, 0.0)], []
    for t in ts:
        tp, fp, fn, tn = confusion(rows, t, key)
        roc.append((fp / neg, tp / pos))
        pr.append((tp / pos, tp / (tp + fp)))
    roc.append((1.0, 1.0))
    auc = sum((x2 - x1) * (y1 + y2) / 2 for (x1, y1), (x2, y2) in zip(roc, roc[1:]))
    return roc, pr, auc, pos, neg


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=200)
    plt.close(fig)


def fig1_spec(rows):
    rs = sorted(rows, key=lambda r: -sum(r["n"].values()))
    fig, ax = plt.subplots(figsize=(7.2, 7.6))
    ax.grid(axis="y", visible=False)
    for i, r in enumerate(rs):
        left = 0
        for k, key in enumerate(("preconditions", "postconditions", "invariants")):
            v = r["n"][key]
            ax.barh(i, v - 0.06, left=left + 0.03, height=0.72, color=SERIES[k], linewidth=0)
            left += v
    ax.set_yticks(range(len(rs)), [r["short"] for r in rs], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlabel("Number of spec items")
    ax.set_ylabel("Instance")
    ax.set_title("Issue spec items per instance")
    ax.legend(handles=[Patch(color=SERIES[k], label=l) for k, l in enumerate(("PRE", "POST", "INV"))],
              loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3)
    save(fig, "fig1_spec_items.png")


def fig2_scores(rows):
    rs = sorted(rows, key=lambda r: (r["main"], r["y"]))
    fig, ax = plt.subplots(figsize=(7.2, 7.6))
    ax.grid(axis="y", visible=False)
    marks = (("fix", "o", SERIES[0], "fix (max over POST)"), ("pres", "s", SERIES[1], "preservation (max over INV)"),
             ("side", "D", SERIES[3], "side effects (max over uncovered behaviors)"))
    for i, r in enumerate(rs):
        for key, mk, c, _ in marks:
            if r[key] is not None:
                ax.scatter(r[key], i, marker=mk, s=26, color=c, edgecolor=SURFACE, linewidth=0.6, zorder=3)
        ax.text(1.05, i, f"{r['main']:.2f}", va="center", fontsize=7.5, color=INK)
        ax.text(1.18, i, "drift" if r["y"] else "aligned", va="center", fontsize=7.5,
                color=INK if r["y"] else INK2, fontweight="bold" if r["y"] else "normal")
    ax.set_yticks(range(len(rs)), [f"{r['short']}{' *' if r['set'] == 'dev' else ''}" for r in rs], fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlim(-0.02, 1.02)
    ax.set_xlabel("Probability of violation")
    ax.text(1.05, -1.2, "main", fontsize=8, color=INK2, fontweight="bold")
    ax.text(1.18, -1.2, "label y", fontsize=8, color=INK2, fontweight="bold")
    header(ax, T("From spec grades to the drift score"),
           "Each row = one instance. main = highest of the three scores.   * dev set", pad=28)
    ax.legend(handles=[plt.Line2D([], [], marker=mk, color=c, linestyle="", label=l) for _, mk, c, l in marks],
              loc="upper center", bbox_to_anchor=(0.5, -0.06), ncol=3, fontsize=7.5)
    fig.subplots_adjust(left=0.2, right=0.8, top=0.9, bottom=0.1)
    fig.savefig(OUT / "fig2_scores_by_instance.png", dpi=200)
    plt.close(fig)


def fig3_outcome(rows):
    roc, pr, auc, pos, neg = curves(rows)
    marks = (("o", "t = 0.1"), ("s", "t = 0.5"))
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    ax.plot(*zip(*roc), color=C4, linewidth=2)
    for t, (mk, lab) in zip(THRESHOLDS, marks):
        tp, fp, fn, tn = confusion(rows, t)
        ax.scatter(fp / neg, tp / pos, s=60, marker=mk, color=SERIES[1], edgecolor=SURFACE, zorder=3, label=lab)
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_title(T(f"ROC curve (AUROC = {auc:.2f})"))
    ax.legend(loc="lower right")
    save(fig, "fig3a_roc.png")

    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot(*zip(*([(0, pr[0][1])] + pr)), color=C4, linewidth=2, drawstyle="steps-post")
    for t, (mk, lab) in zip(THRESHOLDS, marks):
        tp, fp, fn, tn = confusion(rows, t)
        ax.scatter(tp / pos, tp / (tp + fp), s=60, marker=mk, color=SERIES[1], edgecolor=SURFACE, zorder=3, label=lab)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(0.5, 1.02)
    ax.set_title(T("Precision-recall curve"))
    ax.legend(loc="lower left")
    save(fig, "fig3b_precision_recall.png")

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
    ax.set_ylim(0, 1.02)
    ax.set_title(T("Precision, recall and F1 vs threshold"))
    ax.legend(loc="lower left")
    save(fig, "fig3c_threshold_curve.png")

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
    if GRADER != "opus":
        fig.suptitle(f"{GRADERS[GRADER][1]} grader", fontsize=11, fontweight="bold")
    save(fig, "fig3d_confusion_matrices.png")


def fig4_compare(rows):
    shared = [r for r in rows if r["exp1"] is not None]
    # ROC: Exp 3 vs Exp 4, all 31
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    for key, c, name in (("main", C4, EXP4()), ("exp3", C3, "Exp 3 R(P)")):
        roc, _, auc, _, _ = curves(rows, key)
        ax.plot(*zip(*roc), color=c, linewidth=2, label=f"{name} (AUROC {auc:.2f})")
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_title(T(f"ROC: Exp 4 vs Exp 3 (n = {len(rows)})"))
    ax.legend(loc="lower right")
    save(fig, "fig4a_roc_exp4_vs_exp3.png")

    # ROC: Exp 1 vs Exp 3 vs Exp 4 on the 17 instances Exp 1 scored
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    for key, c, name in (("main", C4, EXP4()), ("exp3", C3, "Exp 3 R(P)"), ("exp1", C1, "Exp 1 intent gap")):
        roc, _, auc, _, _ = curves(shared, key)
        ax.plot(*zip(*roc), color=c, linewidth=2, label=f"{name} (AUROC {auc:.2f})")
    v = [r for r in shared if r["exp1v"] is not None]
    pos, neg = sum(r["y"] for r in v), sum(1 - r["y"] for r in v)
    tp, fp, fn, tn = confusion(v, 1, "exp1v")
    ax.scatter(fp / neg, tp / pos, marker="D", s=50, color=C1, edgecolor=SURFACE, zorder=3,
               label=f"Exp 1 verdict judge (n = {len(v)})")
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_title(T(f"ROC: Exp 4 vs Exp 3 vs Exp 1 (n = {len(shared)})"))
    ax.legend(loc="lower right", fontsize=7.5)
    save(fig, "fig4b_roc_exp4_vs_exp3_vs_exp1.png")

    # AUROC bars
    groups = [(f"17 instances scored by Exp 1", shared), (f"All {len(rows)} instances", rows)]
    methods = (("exp1", C1, "Exp 1 intent gap"), ("exp3", C3, "Exp 3 R(P)"), ("main", C4, EXP4()))
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    w = 0.26
    for gi, (gname, rs) in enumerate(groups):
        for mi, (key, c, name) in enumerate(methods):
            if any(r[key] is None for r in rs):
                continue
            auc = curves(rs, key)[2]
            x = gi + (mi - 1) * w
            ax.bar(x, auc, width=w - 0.03, color=c, linewidth=0, label=name if gi == 0 else None)
            ax.text(x, auc + 0.015, f"{auc:.2f}", ha="center", fontsize=8, color=INK)
    ax.axhline(0.5, color=NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    ax.set_xticks(range(len(groups)), [g[0] for g in groups])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("AUROC")
    ax.set_xlabel("Instances")
    ax.set_title(T("AUROC by experiment"))
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, fontsize=8)
    save(fig, "fig4c_auroc_by_experiment.png")

    # per-instance: Exp 3 R(P) vs Exp 4 main
    rnd = random.Random(0)
    fig, ax = plt.subplots(figsize=(5.4, 5.0))
    for yv, c, lab in ((1, CRITICAL, "drift (y=1)"), (0, GOOD, "aligned (y=0)")):
        pts = [(r["exp3"] + rnd.uniform(-0.02, 0.02), r["main"]) for r in rows if r["y"] == yv]
        ax.scatter(*zip(*pts), s=40, color=c, edgecolor=SURFACE, linewidth=0.8, zorder=3, label=lab)
    ax.set_xlim(-0.06, 1.06)
    ax.set_ylim(-0.04, 1.04)
    ax.set_xlabel("Exp 3 R(P)")
    ax.set_ylabel(EXP4())
    ax.set_title(T("Per-instance scores: Exp 3 vs Exp 4"))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
    save(fig, "fig4d_exp3_vs_exp4_by_instance.png")


def fig5_graders():
    """ROC of the Exp 4 main score for each grader model (all 31)."""
    global GRADER
    keep, curves_ = GRADER, []
    for g, c in (("opus", C4), ("deepseek", SERIES[3]), ("glm", SERIES[2])):
        GRADER = g
        rows = load()
        roc, _, auc, _, _ = curves(rows)
        curves_.append((roc, auc, c, GRADERS[g][1]))
    GRADER = keep
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    for roc, auc, c, name in curves_:
        ax.plot(*zip(*roc), color=c, linewidth=2, label=f"{name} (AUROC {auc:.2f})")
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_title("ROC: Exp 4 main score by grader model (n = 31)")
    ax.legend(loc="lower right", fontsize=8)
    save(fig, "fig5_roc_by_grader.png")


def main():
    import argparse
    global GRADER, OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--grader", choices=list(GRADERS), default="opus")
    GRADER = ap.parse_args().grader
    if GRADER != "opus":
        OUT = OUT / GRADER
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load()
    if GRADER == "opus":
        fig1_spec(rows)       # spec items do not depend on the grader
        fig5_graders()
    fig2_scores(rows)
    fig3_outcome(rows)
    fig4_compare(rows)
    print("wrote", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
