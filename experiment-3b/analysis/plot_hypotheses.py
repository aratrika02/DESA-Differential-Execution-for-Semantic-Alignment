"""Experiment 3b: hypotheses step, Experiment 3 (hypotheses-v4) vs Experiment 3b (hypotheses-cf-v6).

    python experiment-3b/analysis/plot_hypotheses.py

Same 31 instances (Experiment 3's batches 00-06). Reads hypotheses_initial.json from
experiment-3/outputs/stage_a/ and experiment-3b/outputs/stage_a/. Style copied from
experiment-3/analysis/plot_results.py. Writes PNGs to experiment-3b/analysis/figures/:
  fig_h1_hypothesis_count.png   hypotheses per instance (K), v4 vs cf-v6
  fig_h2_top_prior.png          top prior per instance, v4 (x) vs cf-v6 (y)
  fig_h3_top_posterior.png      top p_i(1) after the evidence update: Exp 3 (v4, lambda 0.25),
                                Exp 3b (cf-v6, lambda 0.25), Exp 3b (cf-v6, lambda 0.15)
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
OUT = EXP / "analysis" / "figures"
A3, A3B = ROOT / "experiment-3" / "outputs" / "stage_a", EXP / "outputs" / "stage_a"

# reference palette and style (experiment-3/analysis/plot_results.py)
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
NEUTRAL = "#a3a29c"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})


def load():
    ids = []
    for b in range(7):
        ids += (EXP / "exp_population" / "batches" / f"batch_0{b}.txt").read_text().split()
    rows = []
    for iid in ids:
        old = json.loads((A3 / iid / "hypotheses_initial.json").read_text())["hypotheses"]
        new = json.loads((A3B / iid / "hypotheses_initial.json").read_text())["hypotheses"]
        rows.append({"id": iid, "k_old": len(old), "k_new": len(new),
                     "top_old": max(h["prior"] for h in old), "top_new": max(h["prior"] for h in new)})
    return rows


def fig_count(rows):
    ks = range(1, max(max(r["k_old"], r["k_new"]) for r in rows) + 1)
    old, new = Counter(r["k_old"] for r in rows), Counter(r["k_new"] for r in rows)
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    w = 0.38
    for off, cnt, col, lab in ((-w / 2, old, SERIES[0], "Experiment 3 (hypotheses-v4)"),
                               (w / 2, new, SERIES[1], "Experiment 3b (hypotheses-cf-v6)")):
        bars = ax.bar([k + off for k in ks], [cnt.get(k, 0) for k in ks], width=w, color=col, label=lab)
        for bar, k in zip(bars, ks):
            if cnt.get(k, 0):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.2, str(cnt[k]),
                        ha="center", va="bottom", fontsize=8, color=INK2)
    ax.set_xticks(list(ks), [f"K = {k}" for k in ks])
    ax.set_ylabel("Instances")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper right")
    ax.set_title("Hypotheses per instance", loc="left", pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "fig_h1_hypothesis_count.png", dpi=200)
    plt.close(fig)


def fig_top(rows):
    fig, ax = plt.subplots(figsize=(6.4, 6.4))
    ax.plot([0.35, 1.02], [0.35, 1.02], color=NEUTRAL, linewidth=1, linestyle="--", zorder=1)
    ax.text(0.985, 1.0, "no change", color=NEUTRAL, fontsize=8, ha="right", va="bottom", rotation=45)
    single = [r for r in rows if r["k_old"] == 1]
    multi = [r for r in rows if r["k_old"] > 1]
    ax.scatter([r["top_old"] for r in multi], [r["top_new"] for r in multi], s=34, color=SERIES[0],
               edgecolor=SURFACE, linewidth=0.6, zorder=3, label="Experiment 3 had K ≥ 2")
    ax.scatter([r["top_old"] for r in single], [r["top_new"] for r in single], s=34, color=SERIES[1],
               edgecolor=SURFACE, linewidth=0.6, zorder=3, label="Experiment 3 had K = 1 (prior 1.0)")
    ax.set_xlim(0.35, 1.03)
    ax.set_ylim(0.35, 1.03)
    ax.set_aspect("equal")
    ax.set_xlabel("Top prior, Experiment 3 (hypotheses-v4)")
    ax.set_ylabel("Top prior, Experiment 3b (hypotheses-cf-v6)")
    ax.legend(loc="lower right")
    ax.set_title("Weight on the leading hypothesis", loc="left", pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "fig_h2_top_prior.png", dpi=200)
    plt.close(fig)


def fig_posterior(ids):
    edges = [0, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0001]
    labels = ["< 0.6", "0.6–0.7", "0.7–0.8", "0.8–0.9", "0.9–0.95", "0.95–0.99", "≥ 0.99"]
    runs = [("Experiment 3 (hypotheses-v4, λ = 0.25)", A3, "hypotheses_updated.json", SERIES[0]),
            ("Experiment 3b (hypotheses-cf-v6, λ = 0.25)", A3B, "hypotheses_updated_lambda0.25.json", SERIES[3]),
            ("Experiment 3b (hypotheses-cf-v6, λ = 0.15)", A3B, "hypotheses_updated.json", SERIES[1])]
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    w = 0.27
    for n, (lab, base, name, col) in enumerate(runs):
        tops = [max(h["posterior"] for h in json.loads((base / i / name).read_text())["hypotheses"]) for i in ids]
        counts = [sum(edges[k] <= t < edges[k + 1] for t in tops) for k in range(len(labels))]
        bars = ax.bar([k + (n - 1) * w for k in range(len(labels))], counts, width=w, color=col, label=lab)
        for bar, c in zip(bars, counts):
            if c:
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.15, str(c),
                        ha="center", va="bottom", fontsize=7.5, color=INK2)
    ax.set_xticks(range(len(labels)), labels)
    ax.set_xlabel("Top p_i(1) (weight on the leading hypothesis after the evidence update)")
    ax.set_ylabel("Instances")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left")
    ax.set_title("Weight on the leading hypothesis after the evidence update", loc="left", pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "fig_h3_top_posterior.png", dpi=200)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load()
    fig_count(rows)
    fig_top(rows)
    fig_posterior([r["id"] for r in rows])
    print(f"wrote fig_h1_hypothesis_count.png, fig_h2_top_prior.png, fig_h3_top_posterior.png to {OUT}")


if __name__ == "__main__":
    main()
