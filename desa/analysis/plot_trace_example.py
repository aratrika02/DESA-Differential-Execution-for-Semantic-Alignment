"""Worked example for the report: how the traces of test T1 on django-14404 diverge between gold and the candidate.
Event ids, paths and outcomes are copied from
  desa_out/phase2/django__django-14404/20261212-230202/traces/{gold,candidate}/T1.jsonl.gz
and the key results from desa_out/eval/20261213-215348/rules.json. Plain matplotlib, one report column.
  python3 desa/analysis/plot_trace_example.py  ->  desa/analysis/figures/fig_trace_example.png
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = Path(__file__).resolve().parents[2]
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Arial", "Liberation Sans", "DejaVu Sans"]
MONO = ["Liberation Mono", "DejaVu Sans Mono", "monospace"]
INK, INK2 = "#0b0b0b", "#52514e"
GOLD, CAND = "#2a78d6", "#c05200"          # flowchart blue / orange
CAND_FILL, GREY_FILL = "#fdf0e6", "#f7f7f5"
W, H = 34, 44.6
fig = plt.figure(figsize=(3.4, 4.46))
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
LH = {"b": 1.25, "t": 1.2, "m": 1.15}


def box(x, y, w, h, lines, edge, fc="white", lw=0.9):
    """lines: (text, kind) with kind b = bold, t = text, m = code; centred as a block."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.4", fc=fc, ec=edge,
                                lw=lw, zorder=2))
    total = sum(LH[k] for _, k in lines)
    yy = y + h / 2 + total / 2
    for text, k in lines:
        yy -= LH[k]
        kw = dict(fontsize=7, ha="center", va="bottom", color=INK, zorder=3)
        if k == "b":
            kw.update(fontweight="bold", color=edge if edge in (GOLD, CAND) else INK)
        if k == "m":
            kw.update(fontsize=6.5, family=MONO)
        ax.text(x + w / 2, yy + 0.18, text, **kw)
    return (x, y, w, h)


def arrow(p, q, color=INK2, cs="arc3,rad=0"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=7, color=color, lw=0.8,
                                 connectionstyle=cs, zorder=1.5, shrinkA=0, shrinkB=0))


cx = lambda b: b[0] + b[2] / 2
top = lambda b: (cx(b), b[1] + b[3]); bot = lambda b: (cx(b), b[1])
LX, RX, LW = 0.5, 17.4, 16.1

# layout, top down (units of 0.1 in)
Y = 40.0
req = box(0.5, Y, 33.0, 4.0, [("Test T1:  GET /admin/some-view", "b"),
                             ("APPEND_SLASH=True, FORCE_SCRIPT_NAME='/script'", "m"),
                             ("expected: 301 to /script/admin/some-view/", "t")], INK2, GREY_FILL)
ent = box(0.5, 36.6, 33.0, 2.2, [("#1084  enters AdminSite.catch_all_view (both traces)", "t")], INK2)
arrow(bot(req), top(ent))
hb = dict(boxstyle="square,pad=0.15", fc="white", ec="none")
ax.text(LX + LW / 2, 34.7, "Reference fix (gold)", fontsize=7, fontweight="bold", color=GOLD, ha="center",
        va="center", bbox=hb, zorder=3)
ax.text(RX + LW / 2, 34.7, "Candidate patch", fontsize=7, fontweight="bold", color=CAND, ha="center",
        va="center", bbox=hb, zorder=3)

RH, GAP = 5.0, 1.2
rows = [33.3 - RH * (i + 1) - GAP * i for i in range(4)]       # bottom y of each row
g1 = box(LX, rows[0], LW, RH, [("#1091  resolve(path_info + '/')", "t"), ("'/admin/some-view/'", "m"),
                                ("no script prefix", "t")], GOLD)
c1 = box(RX, rows[0], LW, RH, [("Paths diverge", "b"), ("#1090  path =", "t"), ("'/script/admin/some-view/'", "m"),
                                ("#1092  resolve(path)", "t")], CAND, CAND_FILL, lw=1.2)
g2 = box(LX, rows[1], LW, RH, [("#1120  resolve returns", "t"), ("a ResolverMatch", "t")], GOLD)
c2 = box(RX, rows[1], LW, RH, [("#1098–#1108  no pattern matches", "t"), ("'script/admin/some-view/'", "m"),
                                ("#1109–#1118  Resolver404", "t")], CAND)
g3 = box(LX, rows[2], LW, RH, [("#1123  redirect to", "t"), ("'/script/admin/some-view/'", "m")], GOLD)
c3 = box(RX, rows[2], LW, RH, [("#1122  raise Http404", "t"), ("#1138–#8331  handler builds", "t"),
                                ("HttpResponseNotFound", "m")], CAND)
g4 = box(LX, rows[3], LW, RH, [("301, Location", "b"), ("/script/admin/some-view/", "m"), ("both keys pass", "t")], GOLD)
c4 = box(RX, rows[3], LW, RH, [("404, no Location", "b"), ("both keys fail:", "t"),
                                ("T1_location, T1_status", "m")], CAND, CAND_FILL, lw=1.2)
for a, b in ((g1, g2), (g2, g3), (g3, g4), (c1, c2), (c2, c3), (c3, c4)):
    arrow(bot(a), top(b))
arrow((cx(g1), 36.6), top(g1)); arrow((cx(c1), 36.6), top(c1))

VY = rows[3] - GAP - 5.6
ver = box(0.5, VY, 33.0, 5.6, [("Verdict", "b"),
                               ("Rule 0 and Rule 1: drift (5 of 12 tests fail keys that gold passes)", "t"),
                               ("Trace: the URL lookup gets the script-prefixed path,", "t"),
                               ("so the slash redirect becomes a 404", "t")], INK2, GREY_FILL)
arrow(bot(g4), (cx(g4), VY + 5.6)); arrow(bot(c4), (cx(c4), VY + 5.6))
ax.set_ylim(VY - 0.3, 44.3); fig.set_size_inches(3.4, (44.3 - VY + 0.3) / 10)
out = ROOT / "desa/analysis/figures/fig_trace_example.png"
fig.savefig(out, dpi=400, bbox_inches="tight", pad_inches=0.02)
from PIL import Image
w, h = Image.open(out).size; print(out.name, round(w / 400, 2), "x", round(h / 400, 2), "in")
