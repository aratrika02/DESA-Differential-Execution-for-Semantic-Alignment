"""Fault localization figures (no LLM), style as experiment-4b/analysis/progress_report/plot_t05_pr.py.

    python fault_loc_eval/plot_fault_loc.py

Reads the compare.csv files of each setup (agent vs gold; candidate vs gold) and writes to fault_loc_eval/figures/:
  fig_gold_found_b00_05.png       share of batch 0-5 instances where each setup names a gold function
                                  (candidate = the functions the OpenHands patch edits)
  fig_agent_vs_candidate_b00_10.png  batches 0-10: per setup, instances where only the agent, both, only the
                                  candidate's edits, or neither name a gold function
Scored instances only (gold has at least one function/method change).
"""
from __future__ import annotations

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "figures"
SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#a3a29c", "#e4e3df"
BLUE, ORANGE, AQUA, RED, GREY = "#2a78d6", "#eb6834", "#00a888", "#d64545", "#c9c8c2"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.7,
    "legend.frameon": False,
    "font.family": "sans-serif", "font.sans-serif": ["Lato", "Helvetica", "Arial", "DejaVu Sans"],
})

B05 = {"Qwen high": "eval", "Qwen low": "eval_qwen_low", "DeepSeek off": "eval_deepseek_off_nohints",
       "DeepSeek off + hints": "eval_deepseek_off_hints", "Qwen off": "eval_qwen_off_nohints",
       "Qwen off + hints": "eval_qwen_off_hints"}
B10 = {"DeepSeek off + hints": "eval_deepseek_off_hints_b00_10", "DeepSeek off": "eval_deepseek_off_nohints_b00_10",
       "Qwen off + hints": "eval_qwen_off_hints_b00_10", "Qwen off": "eval_qwen_off_nohints_b00_10"}


def hits(folder: str, predictor: str) -> dict:
    """instance -> True/False (gold function named), scored instances only."""
    out = {}
    for r in csv.DictReader(open(ROOT / folder / "compare.csv")):
        if r["predictor"] == predictor and r["target"] == "gold" and r["func_hit"] != "":
            out[r["instance_id"]] = r["func_hit"] == "True"
    return out


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("wrote", OUT / name)


def fig_gold_found():
    rows = [(k, hits(v, "agent")) for k, v in B05.items()]
    rows.append(("Candidate edits", hits("eval", "candidate")))
    n = {len(h) for _, h in rows}
    assert n == {26}, n
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    for i, (lab, h) in enumerate(rows):
        k, m = sum(h.values()), len(h)
        col = GREY if lab == "Candidate edits" else BLUE
        ax.barh(i, 100 * k / m, height=0.55, color=col, linewidth=0)
        ax.text(100 * k / m + 0.6, i, f"{k}/{m}  ({100 * k / m:.1f}%)", va="center", color=INK2, fontsize=8.5)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(50, 100)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Instances where a gold function is named")
    ax.set_title("Fault localization, batches 0–5 (26 scored instances)", loc="left")
    save(fig, "fig_gold_found_b00_05.png")


def fig_vs_candidate():
    cand = hits("eval_deepseek_off_nohints_b00_10", "candidate")
    segs = (("Only the agent", AQUA), ("Both", GREY), ("Only the candidate's edits", ORANGE), ("Neither", RED))
    fig, ax = plt.subplots(figsize=(6.4, 2.9))
    table = []
    for i, (lab, folder) in enumerate(B10.items()):
        h = hits(folder, "agent")
        assert set(h) == set(cand), lab
        c = {"Only the agent": sum(h[x] and not cand[x] for x in h), "Both": sum(h[x] and cand[x] for x in h),
             "Only the candidate's edits": sum(cand[x] and not h[x] for x in h),
             "Neither": sum(not h[x] and not cand[x] for x in h)}
        left = 0
        for s, col in segs:
            v = c[s]
            ax.barh(i, v, left=left, height=0.55, color=col, linewidth=0, edgecolor=SURFACE)
            if v:
                ax.text(left + v / 2, i, str(v), ha="center", va="center", fontsize=8.5,
                        color=INK if s == "Both" else "white")
            left += v
        net = c["Only the agent"] - c["Only the candidate's edits"]
        ax.text(len(h) + 0.6, i, f"net {net:+d}", va="center", color=INK2, fontsize=8.5)
        table.append((lab, c, net, len(h)))
    ax.set_yticks(range(len(B10)), list(B10))
    ax.invert_yaxis()
    ax.set_xlim(0, len(cand) + 6)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(f"Instances (batches 0–10, {len(cand)} scored)")
    ax.set_title("Who names a gold function: agent vs the candidate patch's edits", loc="left")
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for _, c in segs], labels=[s for s, _ in segs],
              ncol=4, loc="upper left", bbox_to_anchor=(0, -0.22), fontsize=8, handlelength=1, columnspacing=1.2)
    save(fig, "fig_agent_vs_candidate_b00_10.png")
    for lab, c, net, n in table:
        oc = c["Only the candidate's edits"]
        print(f"{lab:22s} only agent {c['Only the agent']}, both {c['Both']}, only candidate {oc}, "
              f"neither {c['Neither']}, net {net:+d} (n={n})")


if __name__ == "__main__":
    fig_gold_found()
    fig_vs_candidate()
