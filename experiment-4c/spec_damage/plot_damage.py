"""Spec damage (measure 4): figures (no LLM).

    python experiment-4c/spec_damage/plot_damage.py

Reads damage_scores.csv (run damage_metrics.py first). For each of the 22 drift instances and each condition
(undamaged 4b, D1, D2, D3) the outcome at t = 0.5 is one of:
  caught by a checklist item   some POST/INV has p_violated >= 0.5
  caught by the second check   no item >= 0.5, but an uncovered change has p_unrequested_harm >= 0.5
  missed                       main score < 0.5
Writes to analysis/figures/:
  fig_damage_outcomes.png   stacked bars: how the 22 drift cases are caught per condition
  fig_damage_grid.png       per instance: outcome and main score per condition
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(EXP / "analysis"))
import plot_4c  # noqa: E402  (style, save)
from plot_4c import INK, INK2, SURFACE, plt, short  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

T = 0.5
C_ITEM, C_HARM, C_MISS = "#2a78d6", "#00b894", "#e4e3df"
CONDS = (("4b", "Undamaged\n(Opus spec)"), ("D1", "D1: remove the\ndecisive item"),
         ("D2", "D2: remove all\nfailed items"), ("D3", "D3: remove as many\nother items (control)"))
NOISY = {"django__django-11728", "django__django-12209"}   # flip between identical gradings


def f(v):
    return None if v in ("", "None", None) else float(v)


def outcome(r, c):
    m, so = f(r[f"{c}_main"]), f(r[f"{c}_spec_only"])
    if m < T:
        return "miss"
    return "item" if so is not None and so >= T else "harm"


def fig_outcomes(rows):
    fig, ax = plt.subplots(figsize=(6.8, 3.9))
    x = range(len(CONDS))
    for k, (c, _) in enumerate(CONDS):
        n = {o: sum(outcome(r, c) == o for r in rows) for o in ("item", "harm", "miss")}
        bottom = 0
        for o, col, hatch in (("item", C_ITEM, None), ("harm", C_HARM, None), ("miss", C_MISS, "///")):
            if n[o]:
                ax.bar(k, n[o], bottom=bottom, width=0.6, color=col, edgecolor=SURFACE, linewidth=2, hatch=hatch)
                if n[o] >= 2:
                    ax.text(k, bottom + n[o] / 2, str(n[o]), ha="center", va="center", fontsize=9,
                            color=SURFACE if o == "item" else INK, fontweight="bold")
                else:   # thin segment: label beside the bar
                    ax.text(k + 0.34, bottom + n[o] / 2, str(n[o]), ha="left", va="center", fontsize=9,
                            color=INK, fontweight="bold")
            bottom += n[o]
    ax.set_xticks(list(x), [lab for _, lab in CONDS], fontsize=8)
    ax.set_ylim(0, 22.5); ax.set_yticks([0, 5, 10, 15, 20, 22]); ax.set_ylabel("drift cases (of 22)")
    ax.grid(axis="x", visible=False)
    ax.legend(handles=[Patch(facecolor=C_ITEM, label="caught by a checklist item"),
                       Patch(facecolor=C_HARM, label="caught only by the second check (unrequested change)"),
                       Patch(facecolor=C_MISS, hatch="///", edgecolor=INK2, label="missed")],
              loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1, fontsize=8)
    ax.set_title("How the 22 drift cases are caught when checklist items are removed (t = 0.5)", loc="left", fontsize=9.5)
    fig.tight_layout()
    plot_4c.save(fig, "fig_damage_outcomes.png")


def fig_grid(rows):
    order = sorted(rows, key=lambda r: (sum(outcome(r, c) == "miss" for c, _ in CONDS),
                                        sum(outcome(r, c) == "harm" for c, _ in CONDS)), reverse=True)
    fig, ax = plt.subplots(figsize=(6.4, 7.4))
    col = {"item": C_ITEM, "harm": C_HARM, "miss": C_MISS}
    for yi, r in enumerate(order):
        for xi, (c, _) in enumerate(CONDS):
            o = outcome(r, c)
            ax.add_patch(plt.Rectangle((xi + 0.04, yi + 0.06), 0.92, 0.88, facecolor=col[o], edgecolor=SURFACE,
                                       hatch="///" if o == "miss" else None, linewidth=0))
            ax.text(xi + 0.5, yi + 0.5, f"{f(r[f'{c}_main']):g}", ha="center", va="center", fontsize=8,
                    color=SURFACE if o == "item" else INK)
    ax.set_xlim(0, len(CONDS)); ax.set_ylim(len(order), 0)
    ax.set_xticks([i + 0.5 for i in range(len(CONDS))], [lab for _, lab in CONDS], fontsize=7.5)
    ax.xaxis.tick_top()
    ax.set_yticks([i + 0.5 for i in range(len(order))],
                  [short(r["instance_id"]) + (" †" if r["instance_id"] in NOISY else "") for r in order], fontsize=7.5)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)
    ax.legend(handles=[Patch(facecolor=C_ITEM, label="caught by a checklist item"),
                       Patch(facecolor=C_HARM, label="caught only by the second check"),
                       Patch(facecolor=C_MISS, hatch="///", edgecolor=INK2, label="missed")],
              loc="upper center", bbox_to_anchor=(0.45, -0.01), ncol=3, fontsize=7.5)
    ax.text(0, len(order) + 1.6, "Numbers: drift score (main). † score flips between identical gradings (grader noise).",
            fontsize=7, color=INK2)
    fig.tight_layout()
    plot_4c.save(fig, "fig_damage_grid.png")


def main():
    rows = list(csv.DictReader(open(HERE / "damage_scores.csv")))
    assert len(rows) == 22
    fig_outcomes(rows)
    fig_grid(rows)


if __name__ == "__main__":
    main()
