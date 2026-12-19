"""Ablation figure of the report (Figure 7, one column): balanced accuracy of Rule 0 and Rule 1 per variant and set.

Reads the replayed numbers (experiments/results/report_replay.json, written by
`python -m src.evaluate --config config/cpu.yaml`), so the figure is drawn from recomputed values.
The figure in the report (report/images/fig_ablations_col.png) was drawn earlier with the same values.
    python desa/analysis/plot_ablations_col.py
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
R = json.loads((ROOT / "experiments/results/report_replay.json").read_text())["ablations"]
SETS = [("dev48", "Development (48)"), ("heldout30", "Held-out (30)"), ("dev_sample30", "Dev sample (30)")]
ROWS = ["Full", "V2", "V8a", "V-single", "V-noval", "V0"]
C0, C1, INK2, GRID = "#2a78d6", "#008a17", "#52514e", "#e4e3df"


def value(s, row, rule):
    if row == "V-single":
        return R["single"][f"S|{rule}"]["balanced_acc"] if s == "dev_sample30" else None
    if row == "V-noval":
        return R["novalidation"][s][rule]["balanced_acc"]
    return R["variants"][s][f"{row}|{rule}"]["balanced_acc"]


if any("Lato" in f.name for f in font_manager.fontManager.ttflist):
    plt.rcParams["font.family"] = "Lato"
plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
fig, axes = plt.subplots(1, 3, figsize=(3.4, 2.6), sharey=True)
for ax, (s, title) in zip(axes, SETS):
    full0, full1 = value(s, "Full", "rule0"), value(s, "Full", "rule1")
    ax.axvline(full0, color=C0, ls=":", lw=1)
    ax.axvline(full1, color=C1, ls=":", lw=1)
    for y, row in enumerate(reversed(ROWS)):
        a, b = value(s, row, "rule0"), value(s, row, "rule1")
        if a is None:
            ax.text(0.58, y, "not run", color=INK2, va="center", fontsize=7)
            continue
        ax.plot([a, b], [y, y], color=GRID, lw=1.5, zorder=1)
        ax.scatter(a, y, color=C0, s=22, zorder=3, label="Rule 0 (no gold)")
        ax.scatter(b, y, color=C1, marker="^", s=26, zorder=3, label="Rule 1 (gold)")
    ax.set_title(title, fontsize=7.5)
    ax.set_xlim(0.55, 1.0)
    ax.set_xticks([0.6, 0.8])
axes[0].set_yticks(range(len(ROWS)), list(reversed(ROWS)))
fig.supxlabel("Balanced accuracy", fontsize=8, y=0.08)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h[:2], l[:2], loc="lower center", ncol=2, frameon=False, fontsize=7, bbox_to_anchor=(0.55, -0.06))
fig.tight_layout(rect=(0, 0.06, 1, 1))
out = ROOT / "desa/analysis/figures/fig_ablations_col.png"
fig.savefig(out, dpi=400, bbox_inches="tight")
print("saved", out.relative_to(ROOT))
