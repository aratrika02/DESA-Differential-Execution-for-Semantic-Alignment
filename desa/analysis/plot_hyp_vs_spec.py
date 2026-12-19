"""Exp 3b (hypotheses) vs Exp 4b (specification), 48 development instances: ROC and precision-recall, in the style
of experiment-4b/analysis/plot_curves_4b.py (same colours, markers, curve and AP definitions), redrawn for one report
column (panels stacked) with the report's labels (xarray-6938 = drift, 23 / 25).
Reads experiment-4b/analysis/scores_4b.csv (read-only).   python3 desa/analysis/plot_hyp_vs_spec.py
"""
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiment-4b/analysis"))
from plot_t05_4b import C3B, C4B, INK2, MUTED, SURFACE, T, load  # noqa: E402  (style and data of the 4b figures)
from plot_curves_4b import curve, auroc, avg_precision  # noqa: E402

r2 = lambda v: str(Decimal(str(round(v, 6))).quantize(Decimal("0.01"), ROUND_HALF_UP))
METHODS = (("deepseek", "Specification (Exp 4b)", C4B, "s", "-"), ("exp3b", "Hypotheses (Exp 3b)", C3B, "o", "--"))
plt.rcParams.update({"font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "xtick.labelsize": 7,
                     "ytick.labelsize": 7, "legend.fontsize": 7})

rows = load()
for r in rows:
    if r["instance_id"] == "pydata__xarray-6938":
        r["y"] = 1                                  # report's label (owner's override)
y = [r["y"] for r in rows]
pos, neg = sum(y), len(y) - sum(y)
fig, (a1, a2) = plt.subplots(2, 1, figsize=(3.2, 4.9))
base = pos / len(y)
a1.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=":")
a2.axhline(base, color=MUTED, linewidth=1, linestyle=":")
a2.text(0.02, base - 0.015, f"chance = {r2(base)} ({pos} / {len(y)})", color=INK2, fontsize=7, va="top")
for m, lab, col, mk, ls in METHODS:
    s = [round(r[m], 6) for r in rows]
    pts = curve(y, s)
    auc, ap = auroc(y, s), avg_precision(pts)
    a1.plot([p[0] for p in pts], [p[1] for p in pts], color=col, linewidth=1.6, linestyle=ls, label=f"{lab}  AUROC {r2(auc)}")
    a2.step([p[3] for p in pts], [p[2] for p in pts], where="post", color=col, linewidth=1.6, linestyle=ls,
            label=f"{lab}  AP {r2(ap)}")
    tp = sum(v >= T and c == 1 for v, c in zip(s, y)); fp = sum(v >= T and c == 0 for v, c in zip(s, y))
    a1.scatter(fp / neg, tp / pos, s=40, marker=mk, color=col, edgecolor=SURFACE, linewidth=1, zorder=4)
    a2.scatter(tp / pos, tp / (tp + fp), s=40, marker=mk, color=col, edgecolor=SURFACE, linewidth=1, zorder=4)
    print(f"{lab}: AUROC {auc:.4f} AP {ap:.4f} t=0.5: TP {tp} FP {fp}")
a1.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="False positive rate", ylabel="True positive rate (recall)")
a2.set(xlim=(-0.02, 1.02), ylim=(0.3, 1.03), xlabel="Recall", ylabel="Precision")
a1.set_title("(a) ROC", loc="left", fontweight="bold"); a2.set_title("(b) Precision–recall", loc="left", fontweight="bold")
a1.legend(loc="lower right", handlelength=2.2); a2.legend(loc="center left", handlelength=2.2, bbox_to_anchor=(0, 0.42))
fig.tight_layout(h_pad=1.2)
out = ROOT / "desa/analysis/figures/fig_hyp_vs_spec.png"
fig.savefig(out, dpi=400, bbox_inches="tight")
from PIL import Image
print("saved, width in", round(Image.open(out).size[0] / 400, 2))
