"""Experiment 4: figures comparing the three grader models (Opus 5.5 = main, DeepSeek V4.1 Flash, GLM 5.3).

    python experiment-4/analysis/plot_graders.py
Writes PNGs to experiment-4/analysis/figures/graders/. Same data and style as plot_results.py.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plot_results as pr  # noqa: E402

plt = pr.plt
OUT = pr.EXP / "analysis" / "figures" / "graders"
GR = [("opus", "Opus 5.5", pr.SERIES[0], "o"), ("deepseek", "DeepSeek V4.1 Flash", pr.SERIES[3], "s"),
      ("glm", "GLM 5.3", pr.SERIES[2], "D")]


def load_all():
    data = {}
    for g, *_ in GR:
        pr.GRADER = g
        data[g] = {r["id"]: r for r in pr.load()}
    pr.GRADER = "opus"
    return data


def all_p(g):
    vals = []
    for b in range(7):
        for iid in (pr.EXP / "exp_population" / "batches" / f"batch_0{b}.txt").read_text().split():
            d = json.loads((pr.EXP / "outputs" / "part_b" / iid / pr.GRADERS[g][0]).read_text())
            vals += [x["p_violated"] for x in d["grades"]]
            vals += [o["p_unrequested_harm"] for o in d["other_behaviors"] if o["p_unrequested_harm"] is not None]
    return vals


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=200)
    plt.close(fig)


def fig_a_by_label(data):
    """Main score of every instance, per grader, split by label."""
    rnd = random.Random(0)
    fig, ax = plt.subplots(figsize=(7.2, 4.8))
    for k, (g, name, c, mk) in enumerate(GR):
        for j, (yv, lab) in enumerate(((0, "aligned"), (1, "drift"))):
            x0 = k * 3 + j
            pts = [r["main"] for r in data[g].values() if r["y"] == yv]
            xs = [x0 + rnd.uniform(-0.22, 0.22) for _ in pts]
            ax.scatter(xs, pts, s=34, marker=mk, color=c, alpha=0.9 if yv else 0.55,
                       edgecolor=pr.SURFACE, linewidth=0.6, zorder=3)
            med = sorted(pts)[len(pts) // 2]
            ax.plot([x0 - 0.32, x0 + 0.32], [med, med], color=pr.INK, linewidth=1.6, zorder=4)
    ax.set_xticks([k * 3 + j for k in range(3) for j in range(2)],
                  [f"{name.split()[0]}\n{lab}" for _, name, _, _ in GR for lab in ("aligned", "drift")], fontsize=8.5)
    ax.grid(axis="x", visible=False)
    ax.set_ylim(-0.05, 1.05)
    ax.set_ylabel("Main score")
    ax.set_xlabel("Grader and label y (black bar = median)")
    ax.set_title("Main score by label, per grader")
    save(fig, "fig6a_scores_by_label.png")


def fig_b_instances(data):
    """Per instance: the three graders' main scores, joined by a line (length = disagreement)."""
    ids = sorted(data["opus"], key=lambda i: (data["opus"][i]["y"], data["opus"][i]["main"]))
    fig, ax = plt.subplots(figsize=(7.2, 8.0))
    ax.grid(axis="y", visible=False)
    for row, iid in enumerate(ids):
        vals = [data[g][iid]["main"] for g, *_ in GR]
        ax.plot([min(vals), max(vals)], [row, row], color=pr.GRID if max(vals) - min(vals) < 0.5 else pr.INK2,
                linewidth=2.2, zorder=1)
        for (g, name, c, mk), v in zip(GR, vals):
            ax.scatter(v, row, s=34, marker=mk, color=c, edgecolor=pr.SURFACE, linewidth=0.6, zorder=3)
    r0 = data["opus"]
    ax.set_yticks(range(len(ids)), [f"{r0[i]['short']}  (y={r0[i]['y']})" for i in ids], fontsize=7.5)
    ax.invert_yaxis()
    n0 = sum(r0[i]["y"] == 0 for i in ids)
    ax.axhline(n0 - 0.5, color=pr.NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    ax.set_xlim(-0.03, 1.03)
    ax.set_xlabel("Main score (dark line: graders differ by 0.5 or more)")
    ax.set_ylabel("Instance (aligned above the dashed line, drift below)")
    ax.set_title("Main score per instance, per grader")
    ax.legend(handles=[plt.Line2D([], [], marker=mk, color=c, linestyle="", label=name) for _, name, c, mk in GR],
              loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3)
    save(fig, "fig6b_scores_per_instance.png")


def fig_c_thresholds(data):
    """Recall, specificity and MCC across thresholds, per grader."""
    grid = [i / 100 for i in range(0, 101)]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.8), sharex=True)
    for g, name, c, _ in GR:
        rows = list(data[g].values())
        rec, spec, mcc = [], [], []
        for t in grid:
            tp, fp, fn, tn = pr.confusion(rows, t)
            rec.append(tp / (tp + fn))
            spec.append(tn / (tn + fp))
            den = (tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)
            mcc.append((tp * tn - fp * fn) / math.sqrt(den) if den else float("nan"))
        for ax, vals in zip(axes, (rec, spec, mcc)):
            ax.plot(grid, vals, color=c, linewidth=2, drawstyle="steps-post", label=name)
    for ax, t in zip(axes, ("Recall (drift caught)", "Specificity (aligned left alone)", "MCC")):
        ax.set_title(t)
        ax.set_xlabel("Threshold t")
        ax.set_xlim(0, 1)
    axes[0].set_ylim(0, 1.03)
    axes[1].set_ylim(0, 1.03)
    axes[2].set_ylim(-0.1, 1.03)
    axes[0].set_ylabel("Metric value")
    axes[1].legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3)
    save(fig, "fig6c_metrics_vs_threshold.png")


def fig_d_granularity():
    """How the graders use the 0-1 scale: all p_violated and p_unrequested_harm values."""
    bins = [i / 10 for i in range(11)]
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    w = 0.028
    for k, (g, name, c, _) in enumerate(GR):
        vals = all_p(g)
        counts = [0] * 10
        for v in vals:
            counts[min(9, int(v * 10))] += 1
        share = [x / len(vals) for x in counts]
        xs = [b + 0.05 + (k - 1) * w for b in bins[:-1]]
        ax.bar(xs, share, width=w - 0.004, color=c, linewidth=0,
               label=f"{name} ({len(set(round(v, 3) for v in vals))} distinct values)")
    ax.set_xticks(bins, [f"{b:.1f}" for b in bins])
    ax.set_xlim(-0.01, 1.01)
    ax.set_xlabel("Probability given to a spec item or uncovered behavior (bins of 0.1)")
    ax.set_ylabel("Share of all values")
    ax.set_title("How each grader uses the probability scale")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper center", fontsize=8)
    save(fig, "fig6d_probability_use.png")


def auc_of(pairs):
    pos = [v for v, y in pairs if y]
    neg = [v for v, y in pairs if not y]
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def boot_ci(pairs, n=4000, seed=0):
    """95% CI by class-stratified bootstrap (resample drift and aligned separately)."""
    rnd = random.Random(seed)
    pos = [x for x in pairs if x[1]]
    neg = [x for x in pairs if not x[1]]
    vals = sorted(auc_of([rnd.choice(pos) for _ in pos] + [rnd.choice(neg) for _ in neg]) for _ in range(n))
    return vals[int(0.025 * n)], vals[int(0.975 * n) - 1]


def bars(ax, groups, keyfn):
    """groups: (label, rows_of) or (label, rows_of, key)."""
    w = 0.26
    for k, (g, name, c, _) in enumerate(GR):
        for gi, grp in enumerate(groups):
            rows_of = grp[1]
            kf = grp[2] if len(grp) > 2 else keyfn
            pairs = [(kf(r), r["y"]) for r in rows_of(g)]
            a = auc_of(pairs)
            lo, hi = boot_ci(pairs)
            x = gi + (k - 1) * w
            ax.bar(x, a, width=w - 0.03, color=c, linewidth=0, label=name if gi == 0 else None)
            ax.plot([x, x], [lo, hi], color=pr.INK, linewidth=1.2)
            ax.text(x, hi + 0.015, f"{a:.2f}", ha="center", fontsize=7.5, color=pr.INK)
    ax.axhline(0.5, color=pr.NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
    ax.set_xticks(range(len(groups)), [g[0] for g in groups], fontsize=8.5)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("AUROC (line = 95% bootstrap CI)")
    ax.grid(axis="x", visible=False)


def fig_e_auroc(data):
    """AUROC per grader: main score on three instance sets, and each sub-score on all 31."""
    ev = lambda g: [r for r in data[g].values() if r["set"] == "eval"]
    al = lambda g: list(data[g].values())
    sh = lambda g: [r for r in data[g].values() if r["exp1"] is not None]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    bars(axes[0], [("All 31", al), ("Eval 27", ev), ("17 shared with Exp 1", sh)], lambda r: r["main"])
    axes[0].set_title("AUROC of the main score")
    axes[0].set_xlabel("Instances")
    sub = lambda k: (lambda r: r[k] if r[k] is not None else 0.0)
    bars(axes[1], [("Main", al, sub("main")), ("Fix", al, sub("fix")), ("Preservation", al, sub("pres")),
                   ("Side effects", al, sub("side"))], None)
    axes[1].set_title("AUROC of each score (all 31)")
    axes[1].set_xlabel("Score")
    h, l = axes[0].get_legend_handles_labels()
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.legend(h, l, loc="lower center", ncol=3, frameon=False)
    fig.savefig(OUT / "fig6e_auroc_by_grader.png", dpi=200)
    plt.close(fig)


def fig_f_roc(data):
    """ROC of the main score, one curve per grader, on three instance sets."""
    sets = (("All 31 instances", lambda r: True), ("Eval 27", lambda r: r["set"] == "eval"),
            ("17 shared with Exp 1", lambda r: r["exp1"] is not None))
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.8))
    for ax, (title, keep) in zip(axes, sets):
        ax.plot([0, 1], [0, 1], color=pr.NEUTRAL, linewidth=1, linestyle=(0, (3, 3)))
        for g, name, c, _ in GR:
            rows = [r for r in data[g].values() if keep(r)]
            roc, _, auc, pos, neg = pr.curves(rows)
            ax.plot(*zip(*roc), color=c, linewidth=2, label=f"{name} (AUROC {auc:.2f})")
        if title.startswith("17 shared"):
            rows = [r for r in data["opus"].values() if keep(r)]
            roc, _, auc, _, _ = pr.curves(rows, "exp1")
            ax.plot(*zip(*roc), color=pr.INK2, linewidth=2, linestyle=(0, (5, 2)),
                    label=f"Exp 1 intent gap (AUROC {auc:.2f})")
            v = [r for r in rows if r["exp1v"] is not None]
            tp, fp, fn, tn = pr.confusion(v, 1, "exp1v")
            ax.scatter(fp / (fp + tn), tp / (tp + fn), marker="D", s=46, color=pr.INK2, edgecolor=pr.SURFACE,
                       zorder=4, label=f"Exp 1 verdict judge (n = {len(v)})")
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.02, 1.02)
        ax.set_xlabel("False positive rate")
        ax.set_ylabel("True positive rate")
        ax.set_title(f"{title} ({pos} drift, {neg} aligned)")
        ax.legend(loc="lower right", fontsize=8)
    save(fig, "fig6f_roc_by_grader.png")


def avg_precision(pr_pts):
    """Average precision: sum over thresholds of (recall gain) x precision."""
    ap, prev = 0.0, 0.0
    for rec, prec in pr_pts:
        ap += (rec - prev) * prec
        prev = rec
    return ap


def fig_g_pr(data):
    """Precision-recall of the main score, one curve per grader, on three instance sets."""
    sets = (("All 31 instances", lambda r: True), ("Eval 27", lambda r: r["set"] == "eval"),
            ("17 shared with Exp 1", lambda r: r["exp1"] is not None))
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.8))
    for ax, (title, keep) in zip(axes, sets):
        n_pos = n_all = None
        for g, name, c, _ in GR:
            rows = [r for r in data[g].values() if keep(r)]
            _, pr_pts, _, pos, neg = pr.curves(rows)
            n_pos, n_all = pos, pos + neg
            ax.plot(*zip(*([(0, pr_pts[0][1])] + pr_pts)), color=c, linewidth=2, drawstyle="steps-post",
                    label=f"{name} (AP {avg_precision(pr_pts):.2f})")
        if title.startswith("17 shared"):
            rows = [r for r in data["opus"].values() if keep(r)]
            _, pr_pts, _, _, _ = pr.curves(rows, "exp1")
            ax.plot(*zip(*([(0, pr_pts[0][1])] + pr_pts)), color=pr.INK2, linewidth=2, linestyle=(0, (5, 2)),
                    drawstyle="steps-post", label=f"Exp 1 intent gap (AP {avg_precision(pr_pts):.2f})")
            v = [r for r in rows if r["exp1v"] is not None]
            tp, fp, fn, tn = pr.confusion(v, 1, "exp1v")
            ax.scatter(tp / (tp + fn), tp / (tp + fp), marker="D", s=46, color=pr.INK2, edgecolor=pr.SURFACE,
                       zorder=4, label=f"Exp 1 verdict judge (n = {len(v)})")
        base = n_pos / n_all
        ax.axhline(base, color=pr.NEUTRAL, linewidth=1, linestyle=(0, (3, 3)),
                   label=f"flag every patch (precision {base:.2f})")
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(0, 1.02)
        ax.set_xlabel("Recall")
        ax.set_ylabel("Precision")
        ax.set_title(f"{title} ({n_pos} drift, {n_all - n_pos} aligned)")
        ax.legend(loc="lower right" if title.startswith("17 shared") else "lower left", fontsize=7.5)
    save(fig, "fig6g_precision_recall_by_grader.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = load_all()
    fig_a_by_label(data)
    fig_b_instances(data)
    fig_c_thresholds(data)
    fig_d_granularity()
    fig_e_auroc(data)
    fig_f_roc(data)
    fig_g_pr(data)
    print("wrote", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
