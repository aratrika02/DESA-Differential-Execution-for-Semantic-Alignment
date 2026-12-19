"""ROC curves of Exp 4b / 4c / 4d (spec writer changed, all else equal) on the 48 development instances, with the
report's labels (xarray-6938 = drift). One report column wide. Reads experiment-4d/analysis/scores_4d.csv (read-only).
  python3 desa/analysis/plot_spec_writer_roc.py
"""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parents[2]
rows = list(csv.DictReader(open(ROOT / "experiment-4d/analysis/scores_4d.csv")))
y = {r["instance_id"]: int(r["y"]) for r in rows}
y["pydata__xarray-6938"] = 1                      # report's label (owner's override)
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#a3a29c", "#e4e3df"
ARMS = [("exp4b", "Exp 4b (Opus spec)", "#2a78d6", "-", "o"),
        ("exp4c", "Exp 4c (Kimi spec)", "#008a17", "--", "s"),
        ("exp4d", "Exp 4d (Qwen spec)", "#d55e00", ":", "^")]


def roc(scores):
    pos = sum(y.values()); neg = len(y) - pos
    pts = [(0.0, 0.0)]
    for t in sorted(set(scores.values()), reverse=True):
        tp = sum(1 for i, s in scores.items() if s >= t and y[i]); fp = sum(1 for i, s in scores.items() if s >= t and not y[i])
        pts.append((fp / neg, tp / pos))
    auc = sum(1 if scores[a] > scores[b] else 0.5 if scores[a] == scores[b] else 0
              for a in y if y[a] for b in y if not y[b]) / (pos * neg)
    return pts, auc


from decimal import Decimal, ROUND_HALF_UP
r2 = lambda v: str(Decimal(str(round(v, 6))).quantize(Decimal("0.01"), ROUND_HALF_UP))


def at(scores, t=0.5):
    pos = sum(y.values()); neg = len(y) - pos
    tp = sum(1 for i, s in scores.items() if s >= t and y[i]); fp = sum(1 for i, s in scores.items() if s >= t and not y[i])
    return fp / neg, tp / pos, tp, fp


if any("Lato" in f.name for f in font_manager.fontManager.ttflist):
    plt.rcParams["font.family"] = "Lato"
plt.rcParams.update({"font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
                     "legend.fontsize": 7, "axes.spines.top": False, "axes.spines.right": False,
                     "savefig.dpi": 400, "savefig.bbox": "tight"})
fig, ax = plt.subplots(figsize=(3.0, 2.6))
ax.plot([0, 1], [0, 1], color=GRID, lw=1)
for key, lab, col, ls, mk in ARMS:
    s = {r["instance_id"]: float(r[key]) for r in rows}
    pts, auc = roc(s)
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=col, ls=ls, lw=1.6,
            label=f"{lab}, AUROC {r2(auc)}")
    fx, ty, tp, fp = at(s)
    ax.scatter(fx, ty, marker=mk, s=28, color=col, edgecolor="white", linewidth=0.8, zorder=4)
    print(key, f"AUROC {auc:.3f}", f"at t=0.5: TP {tp} FP {fp}")
ax.set_xlim(-0.02, 1.02); ax.set_ylim(-0.02, 1.02)
ax.set_xlabel("False positive rate (aligned flagged)"); ax.set_ylabel("True positive rate (drift caught)")
ax.legend(loc="lower right", frameon=False, handlelength=2.2)
out = ROOT / "desa/analysis/figures/fig_spec_writer_roc.png"
fig.savefig(out)
from PIL import Image
im = Image.open(out); print("saved", out.name, "width in", round(im.size[0] / 400, 2))
