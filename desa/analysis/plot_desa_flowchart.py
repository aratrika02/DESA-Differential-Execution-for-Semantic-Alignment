"""DESA framework flowchart (one report column wide). Plain matplotlib, no data.
  python3 desa/analysis/plot_desa_flowchart.py  ->  desa/analysis/figures/fig_desa_flowchart.png
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = Path(__file__).resolve().parents[2]
# Arial where installed; otherwise Liberation Sans (metric-compatible with Arial)
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Arial", "Liberation Sans", "DejaVu Sans"]
INK, INK2 = "#0b0b0b", "#52514e"
BAND = {"I": "#eaf2fc", "II": "#e8f5ea", "III": "#fdf0e6", "IV": "#f0ecf8"}
EDGE = {"I": "#2a78d6", "II": "#008a17", "III": "#c05200", "IV": "#6a4fb0"}
W, H = 34, 60
fig = plt.figure(figsize=(3.4, 6.0))
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")


def band(y0, y1, key, title):
    ax.add_patch(FancyBboxPatch((0.3, y0), W - 0.6, y1 - y0, boxstyle="round,pad=0,rounding_size=0.6",
                                fc=BAND[key], ec="none", zorder=0))
    ax.text(1.6, (y0 + y1) / 2, title, fontsize=7.5, fontweight="bold", color=EDGE[key], rotation=90,
            va="center", ha="center")


def box(x, y, w, h, text, key, dashed=False, bold=False, fc="white"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.4", fc=fc,
                                ec=EDGE[key], lw=0.9, ls="--" if dashed else "-", zorder=2))
    ax.text(x + w / 2, y + h / 2, text, fontsize=7, ha="center", va="center", color=INK, zorder=3,
            fontweight="bold" if bold else "normal", linespacing=1.15)
    return (x, y, w, h)


def arrow(p, q, cs="arc3,rad=0", color=INK2):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=7, color=color, lw=0.8,
                                 connectionstyle=cs, zorder=1.5, shrinkA=0, shrinkB=0))


cx = lambda b: b[0] + b[2] / 2
top = lambda b: (cx(b), b[1] + b[3]); bot = lambda b: (cx(b), b[1])
lft = lambda b: (b[0], b[1] + b[3] / 2); rgt = lambda b: (b[0] + b[2], b[1] + b[3] / 2)
X3 = (3.4, 13.4, 23.4); BW = 9.2

inp = box(3.4, 56.4, 29.2, 2.6, "GitHub issue + repository at base commit", "I", bold=True, fc="#f7f7f5")

band(46.0, 55.6, "I", "I. Investigation")
r = box(X3[0], 47.0, BW, 7.6, "Reproducer\nagent\n(script T0,\n3 reruns)", "I")
f = box(X3[1], 47.0, BW, 7.6, "Fault\nlocalization\nagent", "I")
c = box(X3[2], 47.0, BW, 7.6, "Code analysis\n+ auditor\n(evidence:\nexact lines)", "I")
arrow(bot(inp), top(f)); arrow(rgt(r), lft(f)); arrow(rgt(f), lft(c))

band(28.2, 45.2, "II", "II. Test construction")
an = box(X3[0], 37.4, BW, 6.0, "Anchor\ndirect tests\n+ answer keys", "II")
va = box(X3[1], 37.4, BW, 6.0, "Validator\nkeys checked\non buggy (×3)", "II")
pc = box(X3[2], 37.4, BW, 6.0, "Path check\nnew call sites\nor lines?", "II")
ad = box(X3[1], 29.2, BW, 5.6, "Adversary\nsame behaviour,\nnew path", "II")
YE = 44.5                                  # evidence route: down from code analysis, across, down into anchor
ax.plot([cx(c), cx(c), cx(an)], [c[1], YE, YE], color=INK2, lw=0.8, zorder=1.5, solid_joinstyle="miter")
arrow((cx(an), YE), top(an))
ax.text((cx(c) + cx(an)) / 2, YE + 0.25, "evidence", fontsize=7, color=INK2, ha="center", va="bottom", style="italic")
arrow(rgt(an), lft(va)); arrow(rgt(va), lft(pc))
arrow((cx(pc) - 1.0, pc[1]), rgt(ad), cs="arc3,rad=-0.3")
arrow(top(ad), bot(va))
ax.text(cx(an), 32.0, "stop at ≥2 must_change,\n≥1 must_not_break,\n≥2 adversary tests", fontsize=7,
        color=INK2, ha="center", va="center", linespacing=1.1)

su = box(3.4, 23.6, 29.2, 2.8, "Test suite: T0 + tests with answer keys", "II", bold=True, fc="#f7f7f5")
arrow((pc[0] + pc[2] - 1.4, pc[1]), (pc[0] + pc[2] - 1.4, su[1] + su[3]))
ax.text(pc[0] + pc[2] - 2.0, 31.2, "kept\ntests", fontsize=7, color=INK2, ha="right", va="center", style="italic")

band(13.0, 22.8, "III", "III. Execution")
b1 = box(X3[0], 16.0, BW, 5.6, "Buggy\n(base commit)", "III")
b2 = box(X3[1], 16.0, BW, 5.6, "Candidate\npatch", "III")
b3 = box(X3[2], 16.0, BW, 5.6, "Gold patch\n(grader side\nonly)", "III", dashed=True)
for b in (b1, b2, b3):
    arrow((cx(b), su[1]), top(b))
ax.text(18.0, 14.3, "fresh sandbox per version; 2 traced runs\n+ 1 plain run per test", fontsize=7,
        color=INK2, ha="center", va="center", linespacing=1.1)

band(0.3, 12.2, "IV", "IV. Assessment")
d = box(3.4, 1.0, 14.4, 10.2, "Deterministic rules\nRule 0: candidate fails a key\nRule 1: fails a key in a\ntest gold passes\n+ regression checker, if ≥2\nfunctions changed outside\nthe localization", "IV")
l = box(18.2, 1.0, 14.4, 10.2, "LLM judges\nTrace reviewer: tests,\nobservations, traces\nImplementation judge:\npatch + buggy source\nLLM label: either\nsays drift", "IV")
arrow((cx(d), 13.0), top(d)); arrow((cx(l), 13.0), top(l))

out = ROOT / "desa/analysis/figures/fig_desa_flowchart.png"
fig.savefig(out, dpi=400, facecolor="white")
print("saved")
