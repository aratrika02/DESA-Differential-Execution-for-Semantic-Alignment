"""Compare ground truth (y) with SDSL intent analysis (y_hat) for Experiment 1.

y      ground_truth_labelling/llm_labels.csv  llm_label (1 = intent misaligned, 0 = aligned);
       rows with 'disagree' / 'invalid' / 'undetermined' are left out.
y_hat  intent_analysis/pair_scores_batch_*.csv  pair_disagreement (the intent gap,
       0..1, higher = candidate's intent differs more from gold's against the issue).
       Instances flagged when y_hat >= threshold.

Secondary signal (exploratory, not the frozen y_hat): 1 - pair_cand_score, i.e. how badly
the candidate's intent alone covers the issue checklist (no gold involved).

Writes (in this folder):
  joined.csv            one row per instance with y and the scores
  metrics.csv           prevalence, AUROC (+95% bootstrap CI), average precision,
                        best thresholds, confusion counts
  threshold_sweep.csv   precision / recall / F1 / FPR / Youden J at every threshold
  figures/roc_pr.png, figures/threshold.png, figures/scores_by_label.png,
  figures/confusion.png

    python3 experiment-1/y_vs_yhat/compare.py
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
FIG = HERE / "figures"

# Reference palette (dataviz skill), light mode
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "font.size": 10,
    "axes.titlesize": 11, "axes.titleweight": "bold", "legend.frameon": False,
})


# ------------------------------------------------------------------ data

def load() -> list[dict]:
    with (EXP / "ground_truth_labelling" / "llm_labels.csv").open(encoding="utf-8") as h:
        y = {r["instance_id"]: r for r in csv.DictReader(h)}
    review = set()
    rp = EXP / "ground_truth_labelling" / "review.csv"
    if rp.exists():
        with rp.open(encoding="utf-8") as h:
            review = {r["instance_id"] for r in csv.DictReader(h)}
    rows = []
    for path in sorted((EXP / "intent_analysis").glob("pair_scores_batch_*.csv")):
        batch = path.stem.replace("pair_scores_", "")
        with path.open(encoding="utf-8") as h:
            for r in csv.DictReader(h):
                iid = r["instance_id"]
                if r.get("status") != "ok" or iid not in y or y[iid]["llm_label"] not in ("0", "1"):
                    continue
                rows.append({
                    "instance_id": iid, "batch": batch, "category": y[iid]["category"],
                    "y": int(y[iid]["llm_label"]), "y_decision": y[iid].get("decision", ""),
                    "review_flag": iid in review,
                    "yhat": float(r["pair_disagreement"]),
                    "gold_score": float(r["pair_gold_score"]),
                    "cand_score": float(r["pair_cand_score"]),
                    "cand_gap": 1.0 - float(r["pair_cand_score"]),
                })
    return rows


# ------------------------------------------------------------------ metrics

def auroc(scores, labels):
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return None
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def bootstrap_ci(scores, labels, n=4000, seed=0):
    rng = random.Random(seed)
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return None, None
    draws = sorted(auroc([rng.choice(pos) for _ in pos] + [rng.choice(neg) for _ in neg],
                         [1] * len(pos) + [0] * len(neg)) for _ in range(n))
    return draws[int(0.025 * n)], draws[int(0.975 * n)]


def confusion(scores, labels, t):
    tp = sum(1 for s, l in zip(scores, labels) if s >= t and l)
    fp = sum(1 for s, l in zip(scores, labels) if s >= t and not l)
    fn = sum(1 for s, l in zip(scores, labels) if s < t and l)
    tn = sum(1 for s, l in zip(scores, labels) if s < t and not l)
    return tp, fp, fn, tn


def sweep(scores, labels):
    out = []
    for t in sorted(set(scores) | {0.0, 1.0001}):
        tp, fp, fn, tn = confusion(scores, labels, t)
        prec = tp / (tp + fp) if tp + fp else None
        rec = tp / (tp + fn) if tp + fn else 0.0
        fpr = fp / (fp + tn) if fp + tn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec and rec else 0.0
        out.append({"threshold": round(t, 4), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
                    "flagged": tp + fp, "precision": prec, "recall": rec, "fpr": fpr,
                    "f1": f1, "youden_j": rec - fpr})
    return out


def average_precision(scores, labels):
    """Step-wise AP: mean precision at each positive, ties ranked pessimistically."""
    order = sorted(zip(scores, labels), key=lambda x: (-x[0], x[1]))
    tp, ap, P = 0, 0.0, sum(labels)
    for k, (_, l) in enumerate(order, start=1):
        if l:
            tp += 1
            ap += tp / k
    return ap / P if P else None


def summarise(name, scores, labels):
    sw = sweep(scores, labels)
    best_f1 = max(sw, key=lambda r: (r["f1"], r["threshold"]))
    best_j = max(sw, key=lambda r: (r["youden_j"], r["threshold"]))
    lo, hi = bootstrap_ci(scores, labels)
    tp0 = confusion(scores, labels, 1e-9)
    return {
        "signal": name, "n": len(labels), "positives_y1": sum(labels),
        "negatives_y0": len(labels) - sum(labels),
        "prevalence": sum(labels) / len(labels),
        "auroc": auroc(scores, labels), "auroc_ci_low": lo, "auroc_ci_high": hi,
        "average_precision": average_precision(scores, labels),
        "best_f1_threshold": best_f1["threshold"], "best_f1": best_f1["f1"],
        "best_f1_precision": best_f1["precision"], "best_f1_recall": best_f1["recall"],
        "best_f1_tp_fp_fn_tn": "/".join(str(best_f1[k]) for k in ("tp", "fp", "fn", "tn")),
        "best_youden_threshold": best_j["threshold"], "best_youden_j": best_j["youden_j"],
        "best_youden_tp_fp_fn_tn": "/".join(str(best_j[k]) for k in ("tp", "fp", "fn", "tn")),
        "gt0_tp_fp_fn_tn": "/".join(map(str, tp0)),
    }, sw


# ------------------------------------------------------------------ plots

def roc_points(scores, labels):
    P, N = sum(labels), len(labels) - sum(labels)
    pts = [(0.0, 0.0)]
    for t in sorted(set(scores), reverse=True):
        tp, fp, _, _ = confusion(scores, labels, t)
        pts.append((fp / N, tp / P))
    return pts


def pr_points(scores, labels):
    pts = []
    for t in sorted(set(scores), reverse=True):
        tp, fp, fn, _ = confusion(scores, labels, t)
        pts.append((tp / (tp + fn), tp / (tp + fp)))
    return pts


def plot_roc_pr(signals, labels, prevalence):
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4.4))
    for name, scores, color, m in signals:
        xs, ys = zip(*roc_points(scores, labels))
        a.plot(xs, ys, color=color, lw=2, marker="o", ms=5, label=f"{name}  (AUROC {auroc(scores, labels):.2f})")
        rx, py = zip(*pr_points(scores, labels))
        b.plot(rx, py, color=color, lw=2, marker="o", ms=5, drawstyle="steps-post",
               label=f"{name}  (AP {average_precision(scores, labels):.2f})")
    a.plot([0, 1], [0, 1], color=INK2, lw=1, ls="--", label="Chance (0.50)")
    a.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="False positive rate (aligned patches flagged)",
          ylabel="True positive rate (misaligned patches flagged)", title="ROC")
    b.axhline(prevalence, color=INK2, lw=1, ls="--", label=f"Flag everything ({prevalence:.2f})")
    b.set(xlim=(-0.02, 1.02), ylim=(0, 1.05), xlabel="Recall (misaligned patches flagged)",
          ylabel="Precision (flagged that are misaligned)", title="Precision-recall")
    for ax in (a, b):
        ax.legend(loc="lower right", fontsize=8.5)
    n, p = len(labels), sum(labels)
    fig.suptitle(f"SDSL intent analysis vs ground truth: {n} failed patches ({p} misaligned, {n - p} aligned)",
                 fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "roc_pr.png", dpi=160)
    plt.close(fig)


def plot_threshold(sw, title, path):
    ts = [r["threshold"] for r in sw if r["threshold"] <= 1]
    get = lambda k: [(r[k] if r[k] is not None else float("nan")) for r in sw if r["threshold"] <= 1]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.plot(ts, get("precision"), color=BLUE, lw=2, marker="o", ms=5, drawstyle="steps-post", label="Precision")
    ax.plot(ts, get("recall"), color=ORANGE, lw=2, marker="o", ms=5, drawstyle="steps-post", label="Recall")
    ax.plot(ts, get("f1"), color=AQUA, lw=2, marker="o", ms=5, drawstyle="steps-post", label="F1")
    best = max((r for r in sw if r["threshold"] <= 1), key=lambda r: (r["f1"], r["threshold"]))
    ax.axvline(best["threshold"], color=INK2, lw=1, ls=":")
    note = (f"best F1 {best['f1']:.2f} at t = {best['threshold']:.3f}"
            + (" (flags every patch)" if best["fp"] + best["tp"] == best["tp"] + best["fp"] + best["fn"] + best["tn"] else ""))
    ax.text(0.98, 0.95, note, transform=ax.transAxes, ha="right", va="top", fontsize=8.5, color=INK2)
    ax.set(xlim=(-0.02, 1.0), ylim=(0, 1.05), xlabel="Threshold: flag if intent gap (y_hat) ≥ t",
           ylabel="Score", title=title)
    ax.legend(loc="center right", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_scores(rows):
    rows = sorted(rows, key=lambda r: (r["yhat"], r["y"]))
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(rows) + 1.4))
    for k, r in enumerate(rows):
        color = BLUE if r["y"] == 1 else ORANGE
        ax.plot([0, r["yhat"]], [k, k], color=GRID, lw=1.5, zorder=1)
        ax.scatter(r["yhat"], k, s=60, color=color, edgecolor=SURFACE, linewidth=1.5, zorder=3)
        ax.annotate(f"{r['yhat']:.2f}", (r["yhat"], k), xytext=(7, -3), textcoords="offset points",
                    fontsize=7.5, color=INK2)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r["instance_id"] + ("  *" if r["review_flag"] else "") for r in rows], fontsize=8)
    ax.scatter([], [], s=60, color=BLUE, label="Misaligned (y=1)")
    ax.scatter([], [], s=60, color=ORANGE, label="Aligned (y=0)")
    ax.set(xlim=(-0.02, 1.0), ylim=(-0.7, len(rows) - 0.3), xlabel="SDSL intent gap (y_hat)",
           title="Intent gap per failed patch, coloured by ground-truth label")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", fontsize=8.5)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.text(0.99, 0.01, "* y is on the review list (edge-case or split annotator decision)",
             ha="right", va="bottom", fontsize=7.5, color=INK2)
    fig.savefig(FIG / "scores_by_label.png", dpi=160)
    plt.close(fig)


def plot_confusion(tp, fp, fn, tn, t: str):
    fig, ax = plt.subplots(figsize=(4.4, 3.8))
    cells = [[tp, fn], [fp, tn]]
    shades = [["#c9dcf4", "#f6f5f2"], ["#f6f5f2", "#c9dcf4"]]
    for i in range(2):
        for j in range(2):
            ax.add_patch(plt.Rectangle((j, 1 - i), 0.98, 0.98, color=shades[i][j]))
            ax.text(j + 0.49, 1 - i + 0.49, str(cells[i][j]), ha="center", va="center", fontsize=20, color=INK)
    ax.set(xlim=(0, 2), ylim=(0, 2), xticks=[0.49, 1.49], yticks=[1.49, 0.49],
           xticklabels=["Flagged", "Not flagged"], yticklabels=["Misaligned\n(y=1)", "Aligned\n(y=0)"],
           title=t)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "confusion.png", dpi=160)
    plt.close(fig)


# ------------------------------------------------------------------ main

def main() -> int:
    FIG.mkdir(exist_ok=True)
    rows = load()
    labels = [r["y"] for r in rows]
    yhat = [r["yhat"] for r in rows]
    cand = [r["cand_gap"] for r in rows]

    with (HERE / "joined.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["batch"], r["instance_id"])))

    results, sw_main = summarise("y_hat = intent gap (frozen SDSL)", yhat, labels)
    res_cand, sw_cand = summarise("1 - candidate score (exploratory)", cand, labels)
    keep = [i for i, r in enumerate(rows) if not r["review_flag"]]
    res_sens, _ = summarise("y_hat, review-flagged y excluded",
                            [yhat[i] for i in keep], [labels[i] for i in keep])
    with (HERE / "metrics.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=list(results))
        w.writeheader()
        for r in (results, res_cand, res_sens):
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    with (HERE / "threshold_sweep.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=["signal"] + list(sw_main[0]))
        w.writeheader()
        for name, sw in (("y_hat", sw_main), ("1-cand_score", sw_cand)):
            for r in sw:
                w.writerow({"signal": name, **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}})

    prevalence = sum(labels) / len(labels)
    plot_roc_pr([("Intent gap (y_hat)", yhat, BLUE, "o"),
                 ("1 − candidate score (exploratory)", cand, ORANGE, "s")], labels, prevalence)
    plot_threshold(sw_main, "Precision, recall and F1 by threshold: intent gap (y_hat)",
                   FIG / "threshold.png")
    plot_threshold(sw_cand, "Precision, recall and F1 by threshold: 1 − candidate score (exploratory)",
                   FIG / "threshold_cand_score.png")
    plot_scores(rows)
    tp, fp, fn, tn = confusion(yhat, labels, 1e-9)
    plot_confusion(tp, fp, fn, tn, "Flag if y_hat > 0\n(the two patches' intents differ at all)")

    for r in (results, res_cand, res_sens):
        print(f"\n== {r['signal']}")
        for k, v in r.items():
            if k != "signal":
                print(f"   {k:28} {round(v, 4) if isinstance(v, float) else v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
