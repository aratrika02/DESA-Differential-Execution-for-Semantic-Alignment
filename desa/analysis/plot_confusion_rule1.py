"""Confusion matrices: Experiment 4b (best earlier method: DeepSeek grader) vs DESA Rule 1 on the 48 development
instances, and Rule 1 on the 30 held-out instances (batches 11-16). Owner's request 2026-12-14: report Rule 1 only.

  python desa/analysis/plot_confusion_rule1.py
Inputs: latest 48-instance and 30-instance desa_out/eval/<ts>/per_instance.csv (evaluate_rules), Exp 4b scores
(experiment-4b/analysis/scores_4b.csv, column deepseek; flagged at t = 0.5, fixed before any 4b result), labels as
used by evaluate_rules (Astra, human override for xarray-6938). Writes desa_out/eval/figures/confusion_rule1.png.
"""
import csv
import glob
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "desa_out" / "eval" / "figures"
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BLUE, BLUE_DARK = "#2a78d6", "#0b3d91"   # owner, 2026-12-14: blue formatting
plt.rcParams.update({"figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
                     "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "font.size": 9,
                     "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"]})


def latest(n):
    for f in sorted(glob.glob(str(ROOT / "desa_out" / "eval" / "*" / "per_instance.csv")), reverse=True):
        rows = list(csv.DictReader(open(f)))
        if len(rows) == n:
            return rows
    raise SystemExit(f"no {n}-instance evaluate_rules output")


def counts(y, p):
    tp = sum(a and b for a, b in zip(y, p)); fp = sum((not a) and b for a, b in zip(y, p))
    fn = sum(a and not b for a, b in zip(y, p)); tn = sum((not a) and not b for a, b in zip(y, p))
    return tp, fp, fn, tn


def panel(ax, title, sub, c):
    tp, fp, fn, tn = c
    cells = [[(tn, "TN", True), (fp, "FP", False)], [(fn, "FN", False), (tp, "TP", True)]]
    for r in range(2):
        for k in range(2):
            v, name, correct = cells[r][k]
            share = v / max(1, sum(c))                       # cell shade = share of instances (one blue scale)
            ax.add_patch(plt.Rectangle((k, 1 - r), 1, 1, facecolor=BLUE, alpha=0.08 + 0.85 * share,
                                       edgecolor=BLUE_DARK if correct else SURFACE, linewidth=2.2 if correct else 3))
            dark = False                                    # dark text everywhere (white was hard to read on mid blue)
            ax.text(k + 0.5, 1.5 - r + 0.08, str(v), ha="center", va="center", fontsize=20, fontweight="bold",
                    color="white" if dark else BLUE_DARK)
            ax.text(k + 0.5, 1.5 - r - 0.22, name + (" (correct)" if correct else " (error)"), ha="center", va="center",
                    fontsize=8, color="white" if dark else INK2)
    ax.set_xlim(0, 2); ax.set_ylim(0, 2); ax.set_aspect("equal")
    ax.set_xticks([0.5, 1.5]); ax.set_xticklabels(["predicted aligned", "predicted drift"])
    ax.set_yticks([1.5, 0.5]); ax.set_yticklabels(["aligned", "drift"])
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    n = sum(c); rec = tp / (tp + fn); spec = tn / (tn + fp)
    ax.set_title(title, loc="left", fontweight="bold", fontsize=10.5)
    ax.text(0, -0.32, f"{tp + tn}/{n} correct · recall {rec:.2f} · specificity {spec:.2f} · bal. acc {(rec + spec) / 2:.2f}",
            fontsize=8.2, color=INK)
    ax.text(0, -0.5, sub, fontsize=7.6, color=INK2)


def main():
    r48, r30 = latest(48), latest(30)
    S = {r["instance_id"]: r for r in csv.DictReader(open(ROOT / "experiment-4b" / "analysis" / "scores_4b.csv"))}
    st = {r["instance_id"]: r["resolved"] for r in
          csv.DictReader(open(ROOT / "experiment-6" / "exp_population" / "labels_batches_11-16.csv"))}
    y48 = [r["y"] == "1" for r in r48]; y30 = [r["y"] == "1" for r in r30]
    c4b = counts(y48, [float(S[r["instance_id"]]["deepseek"]) >= 0.5 for r in r48])
    c48 = counts(y48, [r["A'+A2"] == "True" for r in r48])
    c30 = counts(y30, [r["A'+A2"] == "True" for r in r30])
    base = counts(y30, [st[r["instance_id"]] == "unresolved" for r in r30])
    b_bal = (base[0] / (base[0] + base[2]) + base[3] / (base[3] + base[1])) / 2
    fig, axs = plt.subplots(1, 3, figsize=(11.5, 4.4))
    panel(axs[0], "Exp 4b, 48 dev instances", "DeepSeek grader, flag at t = 0.5 (fixed before its results)", c4b)
    panel(axs[1], "DESA Rule 1, 48 dev instances", "Rule chosen on these 48 (not blind)", c48)
    panel(axs[2], "DESA Rule 1, 30 held-out instances",
          f"Baseline 'unresolved = drift': {base[0] + base[3]}/30, bal. acc {b_bal:.2f}", c30)
    fig.suptitle(f"Rule 1 (A′+A2) vs Experiment 4b · 48 dev ({sum(y48)} drift) · 30 held-out ({sum(y30)} drift); "
                 "rows = label, columns = prediction", x=0.02, ha="left", fontweight="bold", fontsize=10.5)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "confusion_rule1.png", dpi=200, bbox_inches="tight")
    print("4b", c4b, "rule1_48", c48, "rule1_30", c30, "baseline_30", base, "->", OUT / "confusion_rule1.png")


if __name__ == "__main__":
    main()
