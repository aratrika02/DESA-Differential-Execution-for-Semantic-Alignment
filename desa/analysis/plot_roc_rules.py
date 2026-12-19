"""ROC and precision-recall on all 48 instances: DESA scores vs Experiment 4b (owner's choices, 2026-12-13).

    python desa/analysis/plot_roc_rules.py [--eval desa_out/eval/<ts>/rules.json]

Curves (a score per instance, one point per distinct score):
  Exp 4b         DeepSeek grader score (experiment-4b/analysis/scores_4b.csv, column deepseek); marker at t = 0.5
  Rule 1 score   share of keyed tests gold passes that the candidate fails, + 1 if regression_found = yes
                 (desa/evaluate_rules.py scores.rule1); marker at score > 0 = Rule 1 (A'+A2); uses gold
  Trace score    trace reviewer's stated confidence (yes -> c, no -> 1 - c); marker at >= 0.5 = its yes / no;
                 an instance without a verdict scores 0 (no flag), listed in the output
Points only (yes / no, no score): Rule 0 (A2, no gold), implementation investigator, LLM label (trace OR
implementation). A point has no AUROC; its legend gives balanced accuracy.
Writes desa_out/eval/figures/roc_pr_rules_vs_4b.png.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "desa_out" / "eval" / "figures"
SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#a3a29c", "#e4e3df"
C4B, CAP, CA2 = "#2a78d6", "#1f9d6b", "#9a9893"
CTR, CIM, CLL = "#c2410c", "#7c3aed", "#0b0b0b"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})


def curve(y, s):
    pos, neg = sum(y), len(y) - sum(y)
    pts = [(0.0, 0.0, 1.0, 0.0)]
    for t in sorted(set(s), reverse=True):
        tp = sum(v >= t and c == 1 for v, c in zip(s, y)); fp = sum(v >= t and c == 0 for v, c in zip(s, y))
        pts.append((fp / neg, tp / pos, tp / (tp + fp), tp / pos))
    return pts


def auroc(y, s):
    pos = [v for v, c in zip(s, y) if c == 1]; neg = [v for v, c in zip(s, y) if c == 0]
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def avg_precision(pts):
    return sum((r - r0) * p for (_, _, _, r0), (_, _, p, r) in zip(pts, pts[1:]))


def latest_eval():
    for p in sorted(glob.glob(str(ROOT / "desa_out" / "eval" / "*" / "rules.json")), reverse=True):
        d = json.load(open(p))
        if len(d["ids"]) == 48 and all("scores" in r for r in d["instances"]):
            return Path(p)
    raise SystemExit("no 48-instance evaluate_rules output with scores")


def point(y, flags):
    tp = sum(f and c == 1 for f, c in zip(flags, y)); fp = sum(f and c == 0 for f, c in zip(flags, y))
    pos, neg = sum(y), len(y) - sum(y)
    return tp, fp, fp / neg, tp / pos, (tp / (tp + fp) if tp + fp else 1.0), (tp / pos + (neg - fp) / neg) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval")
    a = ap.parse_args()
    ev = Path(a.eval) if a.eval else latest_eval()
    R = {r["instance_id"]: r for r in json.load(open(ev))["instances"]}
    S = {r["instance_id"]: r for r in csv.DictReader(open(ROOT / "experiment-4b" / "analysis" / "scores_4b.csv"))}
    ids = sorted(R)
    assert set(ids) == set(S) and len(ids) == 48 and all(R[i]["scores"]["rule1"] is not None for i in ids)
    y = [R[i]["y"] for i in ids]          # labels as used by evaluate_rules: Astra, with human overrides (desa/labels_human.csv)
    hum = [i for i in ids if R[i].get("label_source") == "human"]
    no_trace = [i for i in ids if R[i]["scores"]["trace"] is None]
    ag = lambda i, k: (R[i].get("agents") or {}).get(k) == "drift"
    curves = [("Exp 4b (DeepSeek grader, no gold)", C4B, "s", "-", [round(float(S[i]["deepseek"]), 6) for i in ids], 0.5, ">="),
              ("Rule 1 score (keys gold passes + regression; gold)", CAP, "D", "-", [R[i]["scores"]["rule1"] for i in ids], 0.0, ">"),
              ("Trace reviewer confidence (no gold)", CTR, "^", "-", [R[i]["scores"]["trace"] or 0.0 for i in ids], 0.5, ">=")]
    points = [("Rule 0 (A2; no gold)", CA2, "o", [bool(R[i]["rules"]["A2"]) for i in ids]),
              ("Implementation (no gold)", CIM, "v", [ag(i, "implementation") for i in ids]),
              ("LLM label: trace OR implementation", CLL, "*", [ag(i, "trace") or ag(i, "implementation") for i in ids])]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.6, 5.2))
    base = sum(y) / len(y)
    a1.plot([0, 1], [0, 1], color=MUTED, linewidth=1, linestyle=":")
    a2.axhline(base, color=MUTED, linewidth=1, linestyle=":")
    a2.text(0.02, base - 0.015, f"chance = {base:.2f} ({sum(y)} / {len(y)})", color=INK2, fontsize=7.5, va="top")
    for lab, col, mk, ls, s, t, op in curves:
        pts = curve(y, s)
        auc, apr = auroc(y, s), avg_precision(pts)
        a1.plot([p[0] for p in pts], [p[1] for p in pts], color=col, linewidth=2, linestyle=ls, label=f"{lab}:  AUROC {auc:.2f}, AP {apr:.2f}")
        a2.step([p[3] for p in pts], [p[2] for p in pts], where="post", color=col, linewidth=2, linestyle=ls)
        tp, fp, fpr, tpr, prec, bal = point(y, [(v > t) if op == ">" else (v >= t) for v in s])
        a1.scatter(fpr, tpr, s=70, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=4)
        a2.scatter(tpr, prec, s=70, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=4)
        print(f"{lab}: AUROC {auc:.3f}  AP {apr:.3f}  distinct scores {len(set(s))}  marker ({op} {t}): TP {tp} FP {fp} "
              f"FN {sum(y) - tp} TN {len(y) - sum(y) - fp}  bal. acc {bal:.2f}")
    for lab, col, mk, flags in points:
        tp, fp, fpr, tpr, prec, bal = point(y, flags)
        a1.scatter(fpr, tpr, s=90, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=5, label=f"{lab}:  point, bal. acc {bal:.2f}")
        a2.scatter(tpr, prec, s=90, marker=mk, color=col, edgecolor=SURFACE, linewidth=1.2, zorder=5)
        print(f"{lab}: point TP {tp} FP {fp} FN {sum(y) - tp} TN {len(y) - sum(y) - fp}  bal. acc {bal:.2f}")
    if no_trace:
        print("no trace verdict (scored 0):", ", ".join(no_trace))
    a1.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), xlabel="false positive rate (1 − specificity)", ylabel="true positive rate (recall)")
    a2.set(xlim=(-0.02, 1.02), ylim=(0.3, 1.03), xlabel="recall", ylabel="precision")
    a1.set_title("ROC", loc="left"); a2.set_title("Precision–recall", loc="left")
    h, l = a1.get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=2, fontsize=7.5, handlelength=2.2, bbox_to_anchor=(0.5, 0.0))
    n1 = sum(y)
    fig.suptitle(f"DESA vs Experiment 4b, 48 patches ({n1} drift, {len(y) - n1} aligned"
                 + (f"; human label: {', '.join(i.split('__')[1] for i in hum)}" if hum else "")
                 + (f"; no trace verdict: {', '.join(i.split('__')[1] for i in no_trace)}" if no_trace else "") + ")",
                 x=0.06, ha="left", fontweight="bold", fontsize=10)
    fig.tight_layout(rect=(0, 0.17, 1, 1))
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "roc_pr_rules_vs_4b.png", dpi=200, bbox_inches="tight")
    print("eval:", ev.relative_to(ROOT), "-> wrote", (OUT / "roc_pr_rules_vs_4b.png").relative_to(ROOT))


if __name__ == "__main__":
    main()
