"""Experiment 4g: why gold patches were flagged, by spec writer (no LLM).

    python experiment-4g/plot_gold.py

Reads gold_flags_all.csv (hand-checked verdict per flag) and gold_metrics.csv. Each flagged gold patch is counted
once, under the verdict of its highest-scoring flag; ties go to spec error, then gold, then grader, then unclear.
Uses the Exp 4c figure style (Lato). Writes gold_flag_causes_by_spec.png.
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiment-4c" / "analysis"))
from plot_4c import INK, SURFACE, plt  # noqa: E402  (style)

GROUP = {"spec error": "Spec error", "invariant stricter than gold": "Spec error",
         "gold edge bug": "Gold falls short", "gold differs from issue": "Gold falls short",
         "grader error": "Grader error", "unclear": "Unclear"}
TIE = ["Spec error", "Gold falls short", "Grader error", "Unclear"]
STACK = ["Spec error", "Grader error", "Gold falls short", "Unclear"]  # bottom to top
COL = {"Spec error": "#D55E00", "Grader error": "#0072B2", "Gold falls short": "#E69F00", "Unclear": "#BBBBBB"}
SPECS = [("opus", "Claude\nOpus"), ("kimi", "Kimi\nK2.6"), ("qwen", "Qwen4\n35B-A3B")]


def main():
    best = {}
    for r in csv.DictReader(open(HERE / "gold_flags_all.csv")):
        key, c = (r["spec"], r["instance_id"]), GROUP[r["verdict"]]
        rank = (-float(r["p"]), TIE.index(c))
        if key not in best or rank < best[key][0]:
            best[key] = (rank, c)
    tab = {s: Counter(c for (sp, _), (_, c) in best.items() if sp == s) for s, _ in SPECS}
    graded = {r["spec"]: r["instances_graded"] for r in csv.DictReader(open(HERE / "gold_metrics.csv"))}
    for s, _ in SPECS:
        print(s, dict(tab[s]), "graded", graded[s])

    fig, ax = plt.subplots(figsize=(3.6, 3.3))
    ax.grid(axis="x", visible=False)
    w = 0.58
    for x, (s, _) in enumerate(SPECS):
        b = 0
        for c in STACK:
            n = tab[s][c]
            if not n:
                continue
            ax.bar(x, n, bottom=b, width=w, color=COL[c], edgecolor="white", linewidth=1.5)
            ax.text(x, b + n / 2, str(n), ha="center", va="center", fontsize=8.5,
                    color="white" if c in ("Spec error", "Grader error") else INK)
            b += n
        ax.text(x, b + 0.35, f"{b} / {graded[s]}", ha="center", va="bottom", fontsize=8.5)
    b, s_last = 0, SPECS[-1][0]
    for c in STACK:
        ax.text(len(SPECS) - 1 + w / 2 + 0.12, b + tab[s_last][c] / 2, c, va="center", fontsize=8.5,
                bbox=dict(facecolor=SURFACE, edgecolor="none", pad=1))
        b += tab[s_last][c]
    ax.set_xticks(range(len(SPECS)), [l for _, l in SPECS])
    ax.set_xlim(-0.5, len(SPECS) + 0.55)
    ax.set_ylim(0, 20)
    ax.set_yticks([0, 5, 10, 15, 20])
    ax.set_ylabel("Gold patches flagged as drift")
    ax.set_xlabel("Spec writer")
    ax.set_title("Why real fixes were flagged, by spec writer", loc="left")
    out = HERE / "gold_flag_causes_by_spec.png"
    fig.savefig(out, dpi=400, bbox_inches="tight")
    plt.close(fig)
    print("wrote", out)


if __name__ == "__main__":
    main()
