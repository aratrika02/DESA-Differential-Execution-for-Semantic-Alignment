"""Same figures as compare.py, for y1_hat (the intent-comparison verdict).

The verdict is used as an ordered score:
    candidate_more_aligned = 0  <  both_aligned = 1  <  gold_more_aligned = 2
y1_hat = 1 when the score is 2 (gold_more_aligned). The ordered score gives a 3-step ROC / PR
curve; y1_hat is one point on it. The intent gap (y_hat) is drawn alongside for comparison.
Instances: those in joined.csv (the intent-gap set) that also have a verdict in y1hat.csv.

Writes figures/y1hat_roc_pr.png, figures/y1hat_threshold.png, figures/y1hat_by_label.png,
figures/y1hat_confusion.png and y1hat_ordinal_metrics.csv.

    python3 experiment-1/y_vs_yhat/compare_y1hat.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare as C  # noqa: E402  (palette, rcParams, metric helpers)

plt = C.plt
FIG = C.FIG
LEVEL = {"candidate_more_aligned": 0, "both_aligned": 1, "gold_more_aligned": 2}
LEVEL_NAME = {0: "candidate more aligned", 1: "both aligned", 2: "gold more aligned"}


def load():
    with (HERE / "joined.csv").open(encoding="utf-8") as h:
        j = {r["instance_id"]: r for r in csv.DictReader(h)}
    with (HERE / "y1hat.csv").open(encoding="utf-8") as h:
        v = {r["instance_id"]: r for r in csv.DictReader(h) if r["verdict"] in LEVEL}
    rows = []
    for iid, r in j.items():
        if iid in v:
            rows.append({"instance_id": iid, "y": int(r["y"]), "yhat": float(r["yhat"]),
                         "review_flag": r["review_flag"] == "True", "verdict": v[iid]["verdict"],
                         "level": LEVEL[v[iid]["verdict"]], "y1_hat": int(v[iid]["y1_hat"])})
    return rows


def main() -> int:
    rows = load()
    labels = [r["y"] for r in rows]
    lev = [float(r["level"]) for r in rows]
    yhat = [r["yhat"] for r in rows]
    n, P = len(rows), sum(labels)
    N = n - P

    # ---- metrics: ordinal score + y1_hat point
    res, sw = C.summarise("verdict (ordinal 0/1/2)", lev, labels)
    tp, fp, fn, tn = C.confusion(lev, labels, 2)
    point = {"tpr": tp / P, "fpr": fp / N, "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / P}
    with (HERE / "y1hat_ordinal_metrics.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=list(res) + ["y1hat_tp_fp_fn_tn"])
        w.writeheader()
        w.writerow({**{k: (round(x, 4) if isinstance(x, float) else x) for k, x in res.items()},
                    "y1hat_tp_fp_fn_tn": f"{tp}/{fp}/{fn}/{tn}"})

    # ---- ROC + PR
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4.4))
    xs, ys = zip(*C.roc_points(yhat, labels))
    a.plot(xs, ys, color=C.BLUE, lw=2, marker="o", ms=4, alpha=0.55,
           label=f"Intent gap y_hat (AUROC {C.auroc(yhat, labels):.2f})")
    xs, ys = zip(*C.roc_points(lev, labels))
    a.plot(xs, ys, color=C.ORANGE, lw=2.2, marker="o", ms=5,
           label=f"Verdict, ordered (AUROC {C.auroc(lev, labels):.2f})")
    a.scatter([point["fpr"]], [point["tpr"]], s=140, marker="*", color=C.ORANGE, edgecolor=C.INK, linewidth=0.8,
              zorder=5, label=f"y1_hat = gold_more_aligned (TPR {point['tpr']:.2f}, FPR {point['fpr']:.2f})")
    a.plot([0, 1], [0, 1], color=C.INK2, lw=1, ls="--", label="Chance (0.50)")
    a.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="False positive rate (aligned patches flagged)",
          ylabel="True positive rate (misaligned patches flagged)", title="ROC")
    rx, py = zip(*C.pr_points(yhat, labels))
    b.plot(rx, py, color=C.BLUE, lw=2, marker="o", ms=4, alpha=0.55, drawstyle="steps-post",
           label=f"Intent gap y_hat (AP {C.average_precision(yhat, labels):.2f})")
    rx, py = zip(*C.pr_points(lev, labels))
    b.plot(rx, py, color=C.ORANGE, lw=2.2, marker="o", ms=5, drawstyle="steps-post",
           label=f"Verdict, ordered (AP {C.average_precision(lev, labels):.2f})")
    b.scatter([point["recall"]], [point["precision"]], s=140, marker="*", color=C.ORANGE, edgecolor=C.INK,
              linewidth=0.8, zorder=5, label=f"y1_hat (precision {point['precision']:.2f}, recall {point['recall']:.2f})")
    b.axhline(P / n, color=C.INK2, lw=1, ls="--", label=f"Flag everything ({P / n:.2f})")
    b.set(xlim=(-0.02, 1.02), ylim=(0, 1.05), xlabel="Recall (misaligned patches flagged)",
          ylabel="Precision (flagged that are misaligned)", title="Precision-recall")
    for ax in (a, b):
        ax.legend(loc="lower right", fontsize=8)
    fig.suptitle(f"SDSL verdict (y1_hat) vs ground truth: {n} failed patches ({P} misaligned, {N} aligned)",
                 fontsize=11, color=C.INK)
    fig.tight_layout()
    fig.savefig(FIG / "y1hat_roc_pr.png", dpi=160)
    plt.close(fig)

    # ---- threshold plot over the ordered verdict
    cuts = [(0, "≥ candidate more\n(flag all)"), (1, "≥ both aligned"), (2, "= gold more aligned\n(y1_hat)")]
    vals = {k: [] for k in ("precision", "recall", "f1")}
    for t, _ in cuts:
        tp_, fp_, fn_, _tn = C.confusion(lev, labels, t)
        p = tp_ / (tp_ + fp_) if tp_ + fp_ else float("nan")
        r = tp_ / (tp_ + fn_)
        vals["precision"].append(p)
        vals["recall"].append(r)
        vals["f1"].append(2 * p * r / (p + r) if p and r else 0.0)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    xs = list(range(len(cuts)))
    for key, color, name in (("precision", C.BLUE, "Precision"), ("recall", C.ORANGE, "Recall"), ("f1", C.AQUA, "F1")):
        ax.plot(xs, vals[key], color=color, lw=2, marker="o", ms=7, label=name)
        for x, v in zip(xs, vals[key]):
            ax.annotate(f"{v:.2f}", (x, v), xytext=(6, 4), textcoords="offset points", fontsize=8, color=C.INK2)
    ax.set_xticks(xs)
    ax.set_xticklabels([c[1] for c in cuts], fontsize=9)
    ax.set(xlim=(-0.3, 2.5), ylim=(0, 1.08), xlabel="Flag a patch when the verdict is …", ylabel="Score",
           title="Precision, recall and F1 by verdict cut-off")
    ax.legend(loc="lower left", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(FIG / "y1hat_threshold.png", dpi=160)
    plt.close(fig)

    # ---- per-instance: verdict level, coloured by y
    srt = sorted(rows, key=lambda r: (r["level"], r["y"], r["instance_id"]))
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(srt) + 1.4))
    for k, r in enumerate(srt):
        color = C.BLUE if r["y"] == 1 else C.ORANGE
        ax.plot([0, r["level"]], [k, k], color=C.GRID, lw=1.5, zorder=1)
        ax.scatter(r["level"], k, s=60, color=color, edgecolor=C.SURFACE, linewidth=1.5, zorder=3)
    ax.set_yticks(range(len(srt)))
    ax.set_yticklabels([r["instance_id"] + ("  *" if r["review_flag"] else "") for r in srt], fontsize=8)
    ax.set_xticks([0, 1, 2])
    ax.set_xticklabels([LEVEL_NAME[i] for i in (0, 1, 2)], fontsize=9)
    ax.axvspan(1.5, 2.3, color=C.GRID, alpha=0.35, zorder=0)
    ax.text(2.0, len(srt) - 0.4, "y1_hat = 1", ha="center", fontsize=8.5, color=C.INK2)
    ax.scatter([], [], s=60, color=C.BLUE, label="Misaligned (y=1)")
    ax.scatter([], [], s=60, color=C.ORANGE, label="Aligned (y=0)")
    ax.set(xlim=(-0.3, 2.3), ylim=(-0.7, len(srt) + 0.2), xlabel="Verdict judge result",
           title="Verdict per failed patch, coloured by ground-truth label")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", fontsize=8.5)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.text(0.99, 0.01, "* y is on the review list (edge-case or split annotator decision)",
             ha="right", va="bottom", fontsize=7.5, color=C.INK2)
    fig.savefig(FIG / "y1hat_by_label.png", dpi=160)
    plt.close(fig)

    # ---- confusion at y1_hat
    C.plot_confusion(tp, fp, fn, tn, "y1_hat = 1 if gold_more_aligned")
    (FIG / "confusion.png").rename(FIG / "y1hat_confusion.png")
    C.plot_confusion(*C.confusion(yhat, labels, 1e-9), "Flag if y_hat > 0\n(the two patches' intents differ at all)")

    print(f"n={n} ({P} misaligned, {N} aligned)")
    print(f"verdict ordinal AUROC {res['auroc']:.3f} (CI {res['auroc_ci_low']:.2f}-{res['auroc_ci_high']:.2f}), AP {res['average_precision']:.3f}")
    print(f"y1_hat: TP {tp} FP {fp} FN {fn} TN {tn} | TPR {point['tpr']:.3f} FPR {point['fpr']:.3f} precision {point['precision']:.3f}")
    print(f"cut >= both_aligned: {C.confusion(lev, labels, 1)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
