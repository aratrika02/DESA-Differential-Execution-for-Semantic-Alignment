"""Report figures fig_desa_main.png and fig_code_vs_execution.png, compact-legend versions (one report column).
fig_desa_main reads the replayed values (experiments/results/report_replay.json, written by
`python -m src.evaluate --config config/cpu.yaml`), so every printed number is the exact value rounded once.
fig_code_vs_execution: counts from the same replay (modalities). Plain matplotlib.
  python3 desa/analysis/plot_desa_main_compact.py
"""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "desa/analysis/figures"
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#a3a29c", "#e4e3df"
BLUE, LBLUE = "#2a78d6", "#9cc1ea"
r2 = lambda v: str(Decimal(str(round(v, 6))).quantize(Decimal("0.01"), ROUND_HALF_UP))
if any("Lato" in f.name for f in font_manager.fontManager.ttflist):
    plt.rcParams["font.family"] = "sans-serif"; plt.rcParams["font.sans-serif"] = ["Lato", "DejaVu Sans"]
plt.rcParams.update({"font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 7, "ytick.labelsize": 8,
                     "legend.fontsize": 7, "legend.frameon": False, "axes.spines.top": False,
                     "axes.spines.right": False, "xtick.direction": "out", "ytick.direction": "out"})

# ---- fig_desa_main ----
labs = ["Exp 4b (spec grader)", "Rule 0 (no gold)", "Rule 1 (gold)", "Implementation\njudge", "Trace reviewer", "LLM label"]
import json
R = json.loads((ROOT / "experiments/results/report_replay.json").read_text())
D, H = R["desa"]["dev48"], R["desa"]["heldout30"]
KEYS = ["rule0", "rule1", "implementation_judge", "trace_reviewer", "llm_label"]
dev = [R["text"]["table_text_intent"]["exp4b"]["balanced_acc"]] + [D[k]["balanced_acc"] for k in KEYS]
held = [None] + [H[k]["balanced_acc"] for k in KEYS]
BASE = H["baseline_unresolved_is_drift"]["balanced_acc"]
fig, ax = plt.subplots(figsize=(2.85, 2.45))
y = np.arange(len(labs))[::-1]
ax.axvline(BASE, color=INK2, ls="--", lw=0.9, zorder=0)
for yy, d, v in zip(y, dev, held):
    if v is not None:
        ax.plot([min(d, v), max(d, v)], [yy, yy], color=GRID, lw=1.4, zorder=1)
        ax.scatter(v, yy, s=30, color=BLUE, zorder=3)
        ax.text(v, yy - 0.3, r2(v), ha="center", va="top", fontsize=7, color=INK, zorder=4,
                bbox=dict(boxstyle="square,pad=0.1", fc="white", ec="none"))
    else:
        ax.text(0.70, yy, "held-out: not run", ha="center", va="center", fontsize=7, color=INK2)
        ax.text(d - 0.03, yy, r2(d), ha="right", va="center", fontsize=7, color=INK2, zorder=4,
                bbox=dict(boxstyle="square,pad=0.1", fc="white", ec="none"))
    ax.scatter(d, yy, s=30, facecolor="white", edgecolor=BLUE, linewidth=1.3, zorder=3)
ax.axhline(4.5, color=GRID, lw=0.8, zorder=0); ax.axhline(2.5, color=GRID, lw=0.8, zorder=0)
ax.set_yticks(y); ax.set_yticklabels(labs)
ax.set_xlim(0.55, 1.03); ax.set_xticks([0.6, 0.7, 0.8, 0.9, 1.0])
ax.set_ylim(-0.75, len(labs) - 0.25)
ax.set_xlabel("Balanced accuracy (0.5 = chance)")
ax.text(BASE, len(labs) - 0.3, f"baseline {r2(BASE)}", fontsize=7, color=INK2, ha="center", va="bottom")
hs = [Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=BLUE, label="Development (48)"),
      Line2D([], [], marker="o", ls="", color=BLUE, label="Held-out (30)"),
      Line2D([], [], ls="--", color=INK2, label="Unresolved = drift\n(held-out)")]
ax.legend(handles=hs, loc="lower left", bbox_to_anchor=(0.0, 0.0), handlelength=1.4, borderaxespad=0.2,
          labelspacing=0.35, facecolor="white", framealpha=1, frameon=True, edgecolor="none")
fig.savefig(OUT / "fig_desa_main.png", dpi=400, bbox_inches="tight")
plt.close(fig)

# ---- fig_code_vs_execution ----
segs = [("Both right", [43, 25], BLUE, None), ("Only code right", [2, 5], LBLUE, None),
        ("Only execution right", [1, 0], "#7cc48a", "///"), ("Both wrong", [2, 0], MUTED, None)]
tot = np.array([48, 30])
fig, ax = plt.subplots(figsize=(3.05, 1.75))
left = np.zeros(2); yb = np.array([1, 0])
for lab, vals, col, hatch in segs:
    frac = np.array(vals) / tot
    ax.barh(yb, frac, 0.55, left=left, color=col, hatch=hatch, edgecolor="white", linewidth=0.8, label=lab)
    for yy, l, f, v in zip(yb, left, frac, vals):
        if v > 0 and f >= 0.05:
            ax.text(l + f / 2, yy, str(v), ha="center", va="center", fontsize=7, color="white" if col == BLUE else INK)
    left += frac
ax.set_yticks(yb); ax.set_yticklabels(["Development\n(48)", "Held-out\n(30)"])
ax.set_xlim(0, 1); ax.set_xticks([0, 0.25, 0.5, 0.75, 1]); ax.set_xticklabels(["0", "25", "50", "75", "100"])
ax.set_xlabel("Share of instances (%)")
ax.text(1.0, 1.31, "agree 45/48, right 43/45", ha="right", va="bottom", fontsize=7, color=INK2)
ax.text(1.0, 0.31, "agree 25/30, right 25/25", ha="right", va="bottom", fontsize=7, color=INK2)
ax.set_ylim(-0.4, 1.62)
ax.legend(loc="upper center", bbox_to_anchor=(0.4, -0.3), ncol=2, handlelength=1.2, columnspacing=0.8,
          labelspacing=0.3, borderaxespad=0)
fig.savefig(OUT / "fig_code_vs_execution.png", dpi=400, bbox_inches="tight")
plt.close(fig)
from PIL import Image
for f in ("fig_desa_main.png", "fig_code_vs_execution.png"):
    w, h = Image.open(OUT / f).size; print(f, round(w / 400, 2), "x", round(h / 400, 2), "in")
