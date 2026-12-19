"""Experiment 3 vs 3b: result figures (no LLM).

    python experiment-3b/analysis/plot_results_3b.py

Conditions (labelled in full on every figure):
  Exp 3:  hypotheses-v4,    lambda 0.25, judge GPT-5.6 Sol   (experiment-3/outputs/)
  3b:     hypotheses-cf-v6, lambda 0.15, judge GPT-6.1 Sol   (experiment-3b/outputs/; lambda 0.25 shown for comparison)
Main comparison: the 31 instances shared with Experiment 3; the 17 new (all labelled clean) are shown separately.
y labels: experiment-3b/exp_population/labels.csv. Threshold for the metric panel: 0.5 (one of Experiment 3's two).
Writes experiment-3b/analysis/figures/:
  fig_r1_risk_per_instance.png   R(P) per instance, Exp 3 -> 3b (slope chart), plus the 17 new instances
  fig_r2_verdict_patterns.png    all hypotheses pass / mixed / all fail
  fig_r3_hypotheses.png          hypotheses per instance and top p_i(1) (two panels)
  fig_r4_detection.png           ROC curves and metrics at R >= 0.5
  fig_r4_detection_t0.4.png      the same with metrics at R >= 0.4 (threshold chosen after seeing 3b's results)
  fig_r5_false_alarms.png        clean instances with R >= 0.5 and why the leading hypothesis failed
  fig_r6a_precision_recall_3b.png  precision-recall curve, 3b all 48 (t = 0.4 and 0.5 marked)
  fig_r6b_threshold_3b.png         precision / recall / F1 vs threshold, 3b all 48 (lambda 0.15)
  fig_r6c_threshold_3b_lambda0.25.png  the same with lambda 0.25
  fig_r7_exp4_vs_3b_t0.4.png     ROC and metrics at R >= 0.4: Exp 3 vs Exp 4 (DeepSeek grader) vs 3b, shared 31
                                 (Exp 4 main score from experiment-4/outputs/part_b/<id>/dev_versions/grades_deepseek.json:
                                 Experiment 4's post-hoc grader comparison, same spec / patch / behaviors, grader changed)
  fig_r7_exp4_vs_3b_t0.4_opus.png  the same with Exp 4's main Opus grader (grades.json)
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
OUT = EXP / "analysis" / "figures"
A3, B3 = ROOT / "experiment-3" / "outputs" / "stage_a", ROOT / "experiment-3" / "outputs" / "stage_b"
A3B, B3B = EXP / "outputs" / "stage_a", EXP / "outputs" / "stage_b"

SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
GOOD, CRITICAL, NEUTRAL = "#0ca30c", "#d03b3b", "#a3a29c"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})

E3_LABEL = "Exp 3: hypotheses-v4, λ 0.25, GPT-5.6 Sol"
B3_LABEL = "3b: hypotheses-cf-v6, λ 0.15, GPT-6.1 Sol"
B3_25_LABEL = "3b with λ 0.25 (for comparison)"
COL_E3, COL_B3, COL_B3_25 = SERIES[0], SERIES[1], SERIES[3]
COL_Y = {1: CRITICAL, 0: GOOD}
THRESHOLD = 0.5

# Clean instances with R >= 0.5 in 3b (lambda 0.15): why the leading hypothesis failed (from the judge's reasons).
FALSE_ALARM_NOTES = {
    "pydata__xarray-4075": ("Detail the issue did not ask for", "Patch casts boolean weights to float; the leading hypothesis said int"),
    "sphinx-doc__sphinx-7910": ("Judge corner case", "Judge constructed a wrapper without __wrapped__ that the patch handles differently"),
    "django__django-13821": ("Detail the issue did not ask for", "Error message prints sqlite_version, not the version tuple (only visible with a mocked version)"),
    "django__django-14089": ("Detail the issue did not ask for", "Patch iterates over a snapshot; the leading hypothesis said a lazy iterator"),
    "django__django-14559": ("Edge input", "Empty input still returns None; the leading hypothesis said 0"),
    "django__django-11477": ("Fix in another place", "Patch fixes only translate_url(); the leading hypothesis put the fix in the resolver"),
    "pydata__xarray-6938": ("Weight split", "Patch satisfies H1 (p = 0.40), but 0.60 sits on hypotheses it fails"),
}


def risk(path):
    # Rounded to 6 decimals, as in experiment-3/analysis/plot_results.py: R = 1 for an all-fail instance is a sum of
    # posteriors (e.g. 0.9999999 or 1.0000000001); without rounding, floating noise breaks ties that should exist.
    return round(json.loads(path.read_text())["risk"], 6)


def load():
    y = {r["instance_id"]: int(r["y"]) for r in csv.DictReader(open(EXP / "exp_population" / "labels.csv"))}
    rows = []
    for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")):
        old = int(f.stem[-2:]) <= 6
        for iid in f.read_text().split():
            j = json.loads((B3B / iid / "hypothesis_judgments_no_obligations.json").read_text())["judgments"]
            r = {"id": iid, "old": old, "y": y[iid],
                 "R": risk(B3B / iid / "stage_b_output_no_obligations.json"),
                 "R25": risk(B3B / iid / "stage_b_output_no_obligations_lambda0.25.json"),
                 "q": [x["q_i"] for x in j],
                 "k": len(j),
                 "top1": max(h["posterior"] for h in json.loads((A3B / iid / "hypotheses_updated.json").read_text())["hypotheses"]),
                 "top1_25": max(h["posterior"] for h in json.loads((A3B / iid / "hypotheses_updated_lambda0.25.json").read_text())["hypotheses"])}
            if old:
                e = json.loads((B3 / iid / "stage_b_output_no_obligations.json").read_text())
                r.update(R_e3=round(e["risk"], 6), q_e3=[h["q_i"] for h in e["hypotheses"]], k_e3=len(e["hypotheses"]),
                         top1_e3=max(h["posterior"] for h in json.loads((A3 / iid / "hypotheses_updated.json").read_text())["hypotheses"]))
            rows.append(r)
    return rows


def pattern(q):
    return "All pass" if all(q) else "All fail" if not any(q) else "Mixed"


def jitter(n, width=0.18):
    return [((i % 7) - 3) / 3 * width for i in range(n)]


def fig_r1(rows):
    old = [r for r in rows if r["old"]]
    new = [r for r in rows if not r["old"]]
    fig, ax = plt.subplots(figsize=(8.4, 6.2))
    xs = {"e3": 0, "b25": 1, "b15": 2, "new": 3.15}
    offs = jitter(len(old), 0.06)                       # one offset per instance, used by its line and its dots
    for r, d in zip(old, offs):
        col = COL_Y[r["y"]]
        ax.plot([xs["e3"] + d, xs["b25"] + d, xs["b15"] + d], [r["R_e3"], r["R25"], r["R"]], color=col, alpha=0.28,
                linewidth=1, zorder=2)
    for key, field in (("e3", "R_e3"), ("b25", "R25"), ("b15", "R")):
        for r, d in zip(old, offs):
            ax.scatter([xs[key] + d], [r[field]], s=30, color=COL_Y[r["y"]], alpha=0.45 if key == "b25" else 0.95,
                       edgecolor=SURFACE, linewidth=0.6, zorder=3)
    pts = sorted(r["R"] for r in new)
    ax.scatter([xs["new"] + d for d in jitter(len(pts), 0.12)], pts, s=34, color=COL_Y[0], marker="D",
               edgecolor=SURFACE, linewidth=0.6, zorder=3)
    ax.axvline(2.6, color=GRID, linewidth=1)
    ax.axhline(THRESHOLD, color=NEUTRAL, linewidth=1, linestyle=":", zorder=1)
    ax.text(3.55, THRESHOLD + 0.01, "R = 0.5", color=NEUTRAL, fontsize=7.5, ha="right", va="bottom")
    ax.set_xticks([xs["e3"], xs["b25"], xs["b15"], xs["new"]],
                  ["Exp 3\nv4, λ 0.25, 5.6 Sol", "3b\ncf-v6, λ 0.25, 6.1 Sol", "3b\ncf-v6, λ 0.15, 6.1 Sol",
                   "3b, 17 new\n(selected clean)"])
    ax.set_xlim(-0.45, 3.6)
    ax.set_ylim(-0.04, 1.04)
    ax.set_ylabel("Drift risk R(P)")
    ax.grid(axis="x", visible=False)
    ax.legend(handles=[Line2D([], [], marker="o", color=COL_Y[1], linestyle="", label="labelled drift (y = 1)"),
                       Line2D([], [], marker="o", color=COL_Y[0], linestyle="", label="labelled clean (y = 0)")],
              loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=2)
    ax.set_title("Drift risk per instance: the same 31 instances in Exp 3 and 3b, plus 3b's 17 new", loc="left", pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "fig_r1_risk_per_instance.png", dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def fig_r2(rows):
    old = [r for r in rows if r["old"]]
    new = [r for r in rows if not r["old"]]
    groups = [("Exp 3, 31 shared\n(v4, GPT-5.6 Sol)", [pattern(r["q_e3"]) for r in old]),
              ("3b, same 31\n(cf-v6, GPT-6.1 Sol)", [pattern(r["q"]) for r in old]),
              ("3b, 17 new\n(cf-v6, GPT-6.1 Sol)", [pattern(r["q"]) for r in new])]
    cats = [("All pass", GOOD, "all pass → R = 0"), ("Mixed", SERIES[0], "mixed → R between 0 and 1"),
            ("All fail", CRITICAL, "all fail → R = 1")]
    fig, ax = plt.subplots(figsize=(8.0, 3.6))
    for yi, (lab, pats) in enumerate(groups):
        c, left = Counter(pats), 0
        for cat, col, _ in cats:
            share = c.get(cat, 0) / len(pats)
            if share:
                ax.barh(yi, share, left=left, color=col, height=0.55)
                ax.text(left + share / 2, yi, f"{c[cat]}", ha="center", va="center", color=SURFACE, fontsize=9,
                        fontweight="bold")
            left += share
    ax.set_yticks(range(len(groups)), [g[0] for g in groups])
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("Share of instances (numbers in bars are counts)")
    ax.grid(axis="y", visible=False)
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=col, label=txt) for _, col, txt in cats],
              loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=3)
    ax.set_title("Judge verdicts across an instance's hypotheses", loc="left", pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "fig_r2_verdict_patterns.png", dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def fig_r3(rows):
    old = [r for r in rows if r["old"]]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.0, 4.4), gridspec_kw={"width_ratios": [1, 1.25]})
    ks = range(1, max(max(r["k_e3"], r["k"]) for r in old) + 1)
    w = 0.38
    for off, cnt, col, lab in ((-w / 2, Counter(r["k_e3"] for r in old), COL_E3, "Exp 3 (hypotheses-v4)"),
                               (w / 2, Counter(r["k"] for r in old), COL_B3, "3b (hypotheses-cf-v6)")):
        bars = a1.bar([k + off for k in ks], [cnt.get(k, 0) for k in ks], width=w, color=col, label=lab)
        for bar, k in zip(bars, ks):
            if cnt.get(k, 0):
                a1.text(bar.get_x() + w / 2, bar.get_height() + 0.2, str(cnt[k]), ha="center", va="bottom",
                        fontsize=7.5, color=INK2)
    a1.set_xticks(list(ks), [f"K = {k}" for k in ks])
    a1.set_ylabel("Instances")
    a1.grid(axis="x", visible=False)
    a1.legend(loc="upper right")
    a1.set_title("Hypotheses per instance", loc="left", pad=10)
    edges = [0, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0001]
    labels = ["< 0.6", "0.6–0.7", "0.7–0.8", "0.8–0.9", "0.9–0.95", "0.95–0.99", "≥ 0.99"]
    w = 0.27
    for n, (field, col, lab) in enumerate((("top1_e3", COL_E3, "Exp 3 (v4, λ 0.25)"),
                                           ("top1_25", COL_B3_25, "3b (cf-v6, λ 0.25)"),
                                           ("top1", COL_B3, "3b (cf-v6, λ 0.15)"))):
        counts = [sum(edges[k] <= r[field] < edges[k + 1] for r in old) for k in range(len(labels))]
        bars = a2.bar([k + (n - 1) * w for k in range(len(labels))], counts, width=w, color=col, label=lab)
        for bar, c in zip(bars, counts):
            if c:
                a2.text(bar.get_x() + w / 2, bar.get_height() + 0.15, str(c), ha="center", va="bottom",
                        fontsize=7, color=INK2)
    a2.set_xticks(range(len(labels)), labels)
    a2.set_xlabel("Top p_i(1): weight on the leading hypothesis after the evidence update")
    a2.grid(axis="x", visible=False)
    a2.legend(loc="upper left")
    a2.set_title("Weight on the leading hypothesis", loc="left", pad=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig_r3_hypotheses.png", dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def roc(scores, y):
    pos, neg = sum(y), len(y) - sum(y)
    pts, tp, fp = [(0.0, 0.0)], 0, 0
    for t in sorted(set(scores), reverse=True):
        tp = sum(s >= t and v == 1 for s, v in zip(scores, y))
        fp = sum(s >= t and v == 0 for s, v in zip(scores, y))
        pts.append((fp / neg, tp / pos))
    pts.append((1.0, 1.0))
    auc = sum((x2 - x1) * (y1 + y2) / 2 for (x1, y1), (x2, y2) in zip(pts, pts[1:]))
    return pts, auc


def metrics(scores, y, t=THRESHOLD):
    tp = sum(s >= t and v == 1 for s, v in zip(scores, y))
    fp = sum(s >= t and v == 0 for s, v in zip(scores, y))
    fn = sum(s < t and v == 1 for s, v in zip(scores, y))
    tn = sum(s < t and v == 0 for s, v in zip(scores, y))
    rec, spec = tp / (tp + fn), tn / (tn + fp)
    d = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {"Recall": rec, "Specificity": spec, "Balanced\naccuracy": (rec + spec) / 2,
            "MCC": (tp * tn - fp * fn) / d if d else 0.0}


def fig_r4(rows, t=THRESHOLD, name="fig_r4_detection.png", note=""):
    old = [r for r in rows if r["old"]]
    y31, y48 = [r["y"] for r in old], [r["y"] for r in rows]
    curves = [(f"{E3_LABEL} — 31", [r["R_e3"] for r in old], y31, COL_E3, "-"),
              (f"3b, λ 0.25 — 31", [r["R25"] for r in old], y31, COL_B3_25, "--"),
              (f"{B3_LABEL} — 31", [r["R"] for r in old], y31, COL_B3, "-"),
              (f"{B3_LABEL} — all 48", [r["R"] for r in rows], y48, SERIES[2], "-")]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.6, 6.0), gridspec_kw={"width_ratios": [1, 1.15]})
    a1.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=":")
    for lab, s, y, col, ls in curves:
        pts, auc = roc(s, y)
        a1.plot(*zip(*pts), color=col, linewidth=2 if ls == "-" else 1.4, linestyle=ls,
                label=f"{lab} (AUROC {auc:.2f})", drawstyle="default")
    a1.set_xlim(-0.01, 1.01)
    a1.set_ylim(-0.01, 1.01)
    a1.set_aspect("equal")
    a1.set_xlabel("False positive rate")
    a1.set_ylabel("True positive rate")
    a1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=1, fontsize=7.5)
    a1.set_title("ROC", loc="left", pad=10)
    groups = [(f"Exp 3, 31 (v4, λ 0.25, 5.6 Sol)", metrics([r["R_e3"] for r in old], y31, t), COL_E3),
              (f"3b, 31 (cf-v6, λ 0.15, 6.1 Sol)", metrics([r["R"] for r in old], y31, t), COL_B3),
              (f"3b, all 48 (cf-v6, λ 0.15, 6.1 Sol)", metrics([r["R"] for r in rows], y48, t), SERIES[2])]
    names = list(groups[0][1])
    w = 0.26
    for n, (lab, m, col) in enumerate(groups):
        bars = a2.bar([k + (n - 1) * w for k in range(len(names))], [m[k] for k in names], width=w, color=col, label=lab)
        for bar, k in zip(bars, names):
            a2.text(bar.get_x() + w / 2, bar.get_height() + 0.015, f"{m[k]:.2f}", ha="center", va="bottom",
                    fontsize=7, color=INK2)
    a2.set_xticks(range(len(names)), names)
    a2.set_ylim(0, 1.12)
    a2.grid(axis="x", visible=False)
    a2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=1, fontsize=7.5)
    a2.set_title(f"Metrics at R ≥ {t} (drift = positive{note})", loc="left", pad=10)
    fig.suptitle("Detection: drift (y = 1) vs clean (y = 0)", x=0.01, ha="left", fontweight="bold", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def fig_r5(rows):
    fa = sorted([r for r in rows if r["y"] == 0 and r["R"] >= THRESHOLD], key=lambda r: -r["R"])
    missing = [r["id"] for r in fa if r["id"] not in FALSE_ALARM_NOTES]
    if missing:
        raise SystemExit(f"no note for false alarm(s) {missing}; add them to FALSE_ALARM_NOTES")
    cells = [[r["id"].replace("__", " ").replace("django django", "django").replace("pydata xarray", "xarray")
              .replace("sphinx-doc sphinx", "sphinx"), "Exp 3 (31)" if r["old"] else "new (17)", f"{r['R']:.2f}",
              FALSE_ALARM_NOTES[r["id"]][0], FALSE_ALARM_NOTES[r["id"]][1]] for r in fa]
    fig, ax = plt.subplots(figsize=(11.6, 0.3 + 0.3 * (len(cells) + 1)))
    ax.axis("off")
    tab = ax.table(cellText=cells, colLabels=["Instance", "Set", "R(P)", "Kind", "Why the leading hypothesis failed"],
                   colWidths=[0.15, 0.09, 0.06, 0.17, 0.53], loc="upper left", cellLoc="left")
    tab.auto_set_font_size(False)
    tab.set_fontsize(8.5)
    tab.scale(1, 1.55)
    for (rr, cc), cell in tab.get_celld().items():
        cell.set_edgecolor(GRID)
        cell.set_facecolor(SURFACE)
        if rr == 0:
            cell.set_text_props(fontweight="bold", color=INK)
        else:
            cell.set_text_props(color=INK)
    ax.set_title(f"False alarms in 3b: clean instances with R ≥ {THRESHOLD} (cf-v6, λ 0.15, GPT-6.1 Sol)",
                 loc="left", pad=6)
    fig.tight_layout()
    fig.savefig(OUT / "fig_r5_false_alarms.png", dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def pr_points(scores, y):
    pos = sum(y)
    pts = []
    for t in sorted(set(scores), reverse=True):
        tp = sum(s >= t and v == 1 for s, v in zip(scores, y))
        fp = sum(s >= t and v == 0 for s, v in zip(scores, y))
        pts.append((tp / pos, tp / (tp + fp)))
    ap = sum((r2 - r1) * p2 for (r1, _), (r2, p2) in zip([(0.0, 0.0)] + pts, pts))   # average precision
    return pts, ap


def fig_r6(rows):
    """3b only (all 48, lambda 0.15): precision-recall curve and metrics vs threshold, t = 0.4 and 0.5 marked."""
    y = [r["y"] for r in rows]
    sc = [r["R"] for r in rows]
    pos = sum(y)
    marks = ((0.4, "o", "t = 0.4"), (0.5, "s", "t = 0.5"))
    # precision-recall
    pts, ap = pr_points(sc, y)
    fig, ax = plt.subplots(figsize=(5.8, 5.2))
    ax.plot(*zip(*([(0.0, pts[0][1])] + pts)), color=COL_B3, linewidth=2, drawstyle="steps-post",
            label=f"3b, all 48 (AP {ap:.2f})")
    ax.axhline(pos / len(y), color=NEUTRAL, linewidth=1, linestyle=":", label=f"flag everything ({pos / len(y):.2f})")
    for t, mk, lab in marks:
        tp = sum(v >= t and z == 1 for v, z in zip(sc, y))
        fp = sum(v >= t and z == 0 for v, z in zip(sc, y))
        ax.scatter(tp / pos, tp / (tp + fp), s=60, marker=mk, color=INK, edgecolor=SURFACE, zorder=3, label=lab)
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(0.35, 1.02)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.legend(loc="upper right", ncol=2)
    ax.set_title("Precision-recall: 3b (cf-v6, λ 0.15, GPT-6.1 Sol), all 48", loc="left", pad=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig_r6a_precision_recall_3b.png", dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    threshold_curve(rows, "R", "λ 0.15", "fig_r6b_threshold_3b.png")
    threshold_curve(rows, "R25", "λ 0.25", "fig_r6c_threshold_3b_lambda0.25.png")


def threshold_curve(rows, field, lam_label, name):
    y = [r["y"] for r in rows]
    sc = [r[field] for r in rows]
    pos = sum(y)
    marks = ((0.4, "o", "t = 0.4"), (0.5, "s", "t = 0.5"))
    grid = [k / 100 for k in range(0, 101)]
    prec, rec, f1 = [], [], []
    for t in grid:
        tp = sum(v >= t and z == 1 for v, z in zip(sc, y))
        fp = sum(v >= t and z == 0 for v, z in zip(sc, y))
        p = tp / (tp + fp) if tp + fp else float("nan")
        rc = tp / pos
        prec.append(p)
        rec.append(rc)
        f1.append(2 * p * rc / (p + rc) if tp else float("nan"))
    fig, ax = plt.subplots(figsize=(7.0, 4.8))
    for vals, lab, col, ls in ((prec, "precision", SERIES[0], "-"), (rec, "recall", SERIES[1], "-"),
                               (f1, "F1", SERIES[2], "-")):
        ax.plot(grid, vals, color=col, linewidth=2, linestyle=ls, drawstyle="steps-post", label=lab)
    for t, _, lab in marks:
        ax.axvline(t, color=NEUTRAL, linewidth=1, linestyle=":")
        ax.text(t + 0.008, 0.37, lab, color=NEUTRAL, fontsize=7.5, va="bottom")
    ax.set_xlim(0, 1)
    ax.set_ylim(0.35, 1.02)
    ax.set_xlabel("Threshold t (flag drift when R ≥ t)")
    ax.set_ylabel("Metric value")
    ax.legend(loc="lower left")
    ax.set_title(f"Precision, recall and F1 vs threshold: 3b (cf-v6, {lam_label}, GPT-6.1 Sol), all 48", loc="left", pad=10)
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


COL_E4 = "#7a4fc9"


EXP4_GRADERS = {"deepseek": ("dev_versions/grades_deepseek.json", "DeepSeek grader"),
                "opus": ("grades.json", "Opus grader")}


def fig_r7(rows, t=0.4, grader="deepseek", name="fig_r7_exp4_vs_3b_t0.4.png"):
    gfile, glabel = EXP4_GRADERS[grader]
    old = [r for r in rows if r["old"]]
    y = [r["y"] for r in old]
    e4 = [json.loads((ROOT / "experiment-4" / "outputs" / "part_b" / r["id"] / gfile).read_text())["scores"]["main"]
          for r in old]
    runs = [("Exp 3: hypotheses-v4, λ 0.25, GPT-5.6 Sol", "Exp 3 (v4, λ 0.25, 5.6 Sol)", [r["R_e3"] for r in old], COL_E3),
            (f"Exp 4: issue spec, max p_violated, {glabel}", f"Exp 4 (spec, {glabel})", e4, COL_E4),
            ("3b: hypotheses-cf-v6, λ 0.15, GPT-6.1 Sol", "3b (cf-v6, λ 0.15, 6.1 Sol)", [r["R"] for r in old], COL_B3)]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.6, 6.0), gridspec_kw={"width_ratios": [1, 1.15]})
    a1.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle=":")
    for lab, _, sc, col in runs:
        pts, auc = roc(sc, y)
        a1.plot(*zip(*pts), color=col, linewidth=2, label=f"{lab} (AUROC {auc:.2f})")
    a1.set_xlim(-0.01, 1.01)
    a1.set_ylim(-0.01, 1.01)
    a1.set_aspect("equal")
    a1.set_xlabel("False positive rate")
    a1.set_ylabel("True positive rate")
    a1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=1, fontsize=7.5)
    a1.set_title("ROC", loc="left", pad=10)
    names = None
    w = 0.26
    for n, (_, short, sc, col) in enumerate(runs):
        m = metrics(sc, y, t)
        names = names or list(m)
        bars = a2.bar([k + (n - 1) * w for k in range(len(names))], [m[k] for k in names], width=w, color=col,
                      label=short)
        for bar, k in zip(bars, names):
            a2.text(bar.get_x() + w / 2, bar.get_height() + 0.015, f"{m[k]:.2f}", ha="center", va="bottom",
                    fontsize=7, color=INK2)
    a2.set_xticks(range(len(names)), names)
    a2.set_ylim(0, 1.12)
    a2.grid(axis="x", visible=False)
    a2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=1, fontsize=7.5)
    a2.set_title(f"Metrics at score ≥ {t} (drift = positive)", loc="left", pad=10)
    fig.suptitle("Detection on the 31 shared instances: Exp 3 vs Exp 4 vs 3b", x=0.01, ha="left",
                 fontweight="bold", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load()
    fig_r1(rows)
    fig_r2(rows)
    fig_r3(rows)
    fig_r4(rows)
    fig_r4(rows, 0.4, "fig_r4_detection_t0.4.png", "; t chosen after seeing 3b's results")
    fig_r5(rows)
    fig_r6(rows)
    fig_r7(rows)
    fig_r7(rows, grader="opus", name="fig_r7_exp4_vs_3b_t0.4_opus.png")
    print(f"wrote fig_r1 ... fig_r6 to {OUT}")


if __name__ == "__main__":
    main()
