"""Grader noise vs spec swap, 48 instances (no LLM).

    python experiment-4c/grader_noise/plot_noise.py

Reads grader_noise/noise_scores.csv (run noise_metrics.py first; runs 4b, noise1, noise2 = same Opus spec, same
DeepSeek grader, repeated) and analysis/scores_4c.csv (exp4c = Kimi K2.6 spec, same grader). A score >= 0.5 is a flag.
Writes to analysis/figures/:
  fig_noise_roc.png        ROC: the three Opus-spec runs (blue) and 4c (green)
  fig_noise_metrics.png    AUROC and MCC at t = 0.5 per run; flags flipped and instances moving >= 0.3 vs 4b
  fig_noise_instances.png  per instance: largest score change across the three Opus-spec runs (x) vs |4c - 4b| (y)
"""

from __future__ import annotations

import csv
import itertools
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(EXP / "analysis"))
from plot_4c import C4B, C4C, GRID, INK, INK2, MUTED, SURFACE, T, auroc, curve, plt, short  # noqa: E402
import plot_4c  # noqa: E402

RUNS = (("4b", "4b (Opus spec, run 1)", "-"), ("noise1", "noise1 (Opus spec, run 2)", "--"),
        ("noise2", "noise2 (Opus spec, run 3)", ":"))


def load():
    rows = list(csv.DictReader(open(HERE / "noise_scores.csv")))
    s4c = {r["instance_id"]: round(float(r["exp4c"]), 6) for r in csv.DictReader(open(EXP / "analysis" / "scores_4c.csv"))}
    for r in rows:
        r["y"] = int(r["y"])
        for k, *_ in RUNS:
            r[k] = round(float(r[k]), 6)
        r["exp4c"] = s4c[r["instance_id"]]
    assert len(rows) == 48
    return rows


def mcc(y, s):
    tp = sum(v >= T and c for v, c in zip(s, y)); fp = sum(v >= T and not c for v, c in zip(s, y))
    fn = sum(v < T and c for v, c in zip(s, y)); tn = sum(v < T and not c for v, c in zip(s, y))
    den = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return (tp * tn - fp * fn) / den if den else 0.0


def fig_roc(rows):
    y = [r["y"] for r in rows]
    fig, ax = plt.subplots(figsize=(5.2, 4.4))
    ax.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=":")
    for k, lab, ls in RUNS:
        s = [r[k] for r in rows]; pts = curve(y, s)
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=C4B, linewidth=1.6, linestyle=ls,
                label=f"{lab}  AUROC {auroc(y, s):.2f}")
    s = [r["exp4c"] for r in rows]; pts = curve(y, s)
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=C4C, linewidth=2.4, linestyle="-",
            label=f"4c (Kimi K2.6 spec)  AUROC {auroc(y, s):.2f}")
    ax.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="false positive rate", ylabel="true positive rate (recall)")
    ax.legend(loc="lower right", fontsize=7.5, handlelength=2.6)
    ax.set_title("ROC: grader rerun on the same spec (blue) vs spec swap (green)", loc="left", fontsize=9.5)
    fig.tight_layout()
    plot_4c.save(fig, "fig_noise_roc.png")


def fig_metrics(rows):
    y = [r["y"] for r in rows]
    names = [lab for _, lab, _ in RUNS] + ["4c (Kimi K2.6 spec)"]
    keys = [k for k, *_ in RUNS] + ["exp4c"]
    cols = [C4B] * 3 + [C4C]
    au = [auroc(y, [r[k] for r in rows]) for k in keys]
    mc = [mcc(y, [r[k] for r in rows]) for k in keys]
    flips = [sum((r["4b"] >= T) != (r[k] >= T) for r in rows) for k in keys[1:]]
    big = [sum(abs(r["4b"] - r[k]) >= 0.3 for r in rows) for k in keys[1:]]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 3.4), gridspec_kw={"width_ratios": [1.15, 1]})
    yy = list(range(len(names)))
    for j, (vals, lab, mk) in enumerate(((au, "AUROC", "o"), (mc, "MCC at t = 0.5", "D"))):
        off = -0.12 if j == 0 else 0.12
        lo, hi = min(vals[:3]), max(vals[:3])
        a1.plot([lo, hi], [-0.6 + off * 0] * 2, alpha=0)  # keep limits
        a1.axvspan(lo, hi, ymin=0, ymax=1, color=C4B, alpha=0.07 if j == 0 else 0.0)
        for i, v in enumerate(vals):
            a1.scatter(v, i + off, marker=mk, s=46, color=cols[i], edgecolor=SURFACE, linewidth=1, zorder=3,
                       label=lab if i == 0 else None)
            a1.text(v + 0.012, i + off, f"{v:.2f}", va="center", fontsize=7, color=INK2)
    a1.set_yticks(yy, names); a1.invert_yaxis(); a1.set_xlim(0.55, 1.03)
    a1.grid(axis="y", visible=False)
    a1.legend(handles=[plt.Line2D([], [], marker="o", linestyle="", color=INK2, label="AUROC"),
                       plt.Line2D([], [], marker="D", linestyle="", color=INK2, label="MCC at t = 0.5")],
              loc="upper left", fontsize=7.5)
    a1.set_title("Detection quality (shaded: AUROC range of the 3 Opus-spec runs)", loc="left", fontsize=8.5)
    lab2 = names[1:]
    x = list(range(len(lab2))); w = 0.36
    for i in x:
        a2.bar(i - w / 2 - 0.02, flips[i], width=w, color=cols[i + 1], linewidth=0)
        a2.bar(i + w / 2 + 0.02, big[i], width=w, color=cols[i + 1], linewidth=0, hatch="////", edgecolor=SURFACE)
        a2.text(i - w / 2 - 0.02, flips[i] + 0.15, str(flips[i]), ha="center", fontsize=7.5, color=INK2)
        a2.text(i + w / 2 + 0.02, big[i] + 0.15, str(big[i]), ha="center", fontsize=7.5, color=INK2)
    a2.set_xticks(x, ["noise1\n(Opus spec)", "noise2\n(Opus spec)", "4c\n(Kimi spec)"], fontsize=8)
    a2.set_ylim(0, 11); a2.grid(axis="x", visible=False)
    from matplotlib.patches import Patch
    a2.legend(handles=[Patch(facecolor=MUTED, label="flags flipped at t = 0.5"),
                       Patch(facecolor=MUTED, hatch="////", edgecolor=SURFACE, label="instances moving ≥ 0.3")],
              loc="upper left", fontsize=7.5)
    a2.set_title("Change vs 4b run 1 (48 instances)", loc="left", fontsize=8.5)
    fig.tight_layout()
    plot_4c.save(fig, "fig_noise_metrics.png")


def fig_instances(rows):
    fig, ax = plt.subplots(figsize=(5.6, 4.8))
    for r in rows:
        runs = [r[k] for k, *_ in RUNS]
        r["noise"] = max(abs(a - b) for a, b in itertools.combinations(runs, 2))
        r["swap"] = abs(r["exp4c"] - r["4b"])
    ax.plot([0, 1], [0, 1], color=GRID, linewidth=1)
    from collections import Counter
    grp = Counter((round(r["noise"], 3), round(r["swap"], 3), r["y"]) for r in rows)
    for (x, yv, y), n in grp.items():
        ax.scatter(x, yv, s=34 + 20 * (n - 1), facecolor=INK if y else SURFACE, edgecolor=INK, linewidth=1.1, zorder=3)

    place = {"xarray-6721": (0.12, 1.06), "django-13821": (0.12, 0.99), "django-15973": (0.12, 0.92),
             "django-14787": (0.12, 0.85), "sphinx-7985": (0.40, 0.72), "django-11728": (0.72, 0.62),
             "sphinx-7910": (0.62, 1.06), "django-10914": (0.80, 0.2), "django-13551": (0.36, 0.30)}
    for r in rows:
        nm = short(r["instance_id"])
        if nm in place:
            ax.annotate(nm, (r["noise"], r["swap"]), xytext=place[nm], fontsize=7, color=INK2, va="center",
                        arrowprops=dict(arrowstyle="-", color=MUTED, linewidth=0.6, shrinkA=1, shrinkB=4))
    ax.set(xlim=(-0.04, 1.05), ylim=(-0.09, 1.1), xlabel="grader noise: largest change across 3 runs, same Opus spec",
           ylabel="spec swap: |4c − 4b|")
    ax.legend(handles=[plt.Line2D([], [], marker="o", linestyle="", markerfacecolor=INK, markeredgecolor=INK, label="drift (y = 1)"),
                       plt.Line2D([], [], marker="o", linestyle="", markerfacecolor=SURFACE, markeredgecolor=INK, label="clean (y = 0)")],
              loc="center right", fontsize=7.5)
    ax.set_title("Per instance: score change from noise vs from the spec swap", loc="left", fontsize=9.5)
    small = sum(r["noise"] < 0.3 and r["swap"] < 0.3 for r in rows)
    ax.text(0, -0.16, "Above the diagonal: the spec swap moved the score more than reruns did. Larger markers: several "
            f"instances at one point.\nBottom-left (both changes < 0.3): {small} of 48 instances.",
            transform=ax.transAxes, fontsize=7, color=INK2, va="top")
    fig.tight_layout()
    plot_4c.save(fig, "fig_noise_instances.png")


def main():
    rows = load()
    fig_roc(rows); fig_metrics(rows); fig_instances(rows)


if __name__ == "__main__":
    main()
