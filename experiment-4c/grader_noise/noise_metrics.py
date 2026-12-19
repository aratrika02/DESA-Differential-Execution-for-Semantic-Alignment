"""Grader-noise baseline metrics (no LLM).

    python experiment-4c/grader_noise/noise_metrics.py

Runs compared: "4b" = experiment-4b/outputs/part_b/<id>/dev_versions/grades_deepseek.json (original DeepSeek grades),
and every run tag under grader_noise/outputs/ (e.g. noise1, noise2). Same 48 instances, labels and thresholds as 4b/4c.
Per run: AUROC; TP/FP/FN/TN, MCC at t = 0.5 / 0.4 / 0.1. Per pair of runs: mean and max absolute difference of
scores.main, number of instances whose flag at t = 0.5 differs, Spearman rank correlation.
Writes grader_noise/noise_scores.csv and noise_metrics.csv.
"""

from __future__ import annotations

import csv
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
sys.path.insert(0, str(EXP / "analysis"))
from metrics_4c import at_threshold, auroc, main_score  # noqa: E402

THRESHOLDS = (0.5, 0.4, 0.1)


def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else None


def main():
    labels = {r["instance_id"]: int(r["y"]) for r in csv.DictReader(open(EXP / "exp_population" / "labels.csv"))}
    ids = [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()]
    tags = sorted(p.name for p in (HERE / "outputs").glob("*") if p.is_dir()) if (HERE / "outputs").exists() else []
    runs = {"4b": {i: main_score(ROOT / "experiment-4b" / "outputs" / "part_b" / i / "dev_versions" / "grades_deepseek.json")
                   for i in ids}}
    for t in tags:
        runs[t] = {i: main_score(HERE / "outputs" / t / i / "grades.json") for i in ids}
    with open(HERE / "noise_scores.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["instance_id", "y"] + list(runs))
        for i in ids:
            w.writerow([i, labels[i]] + [runs[r][i] for r in runs])

    out = []
    print(f"{'run':8} {'n':>3} {'AUROC':>6}  " + "  ".join(f"t={t}: TP/FP/FN/TN MCC" for t in THRESHOLDS))
    for r, sc in runs.items():
        have = [i for i in ids if sc[i] is not None]
        y, s = [labels[i] for i in have], [sc[i] for i in have]
        row = {"kind": "run", "run": r, "n": len(have), "AUROC": auroc(y, s)}
        cells = []
        for t in THRESHOLDS:
            m = at_threshold(y, s, t)
            row.update({f"t{t}_{k}": m[k] for k in ("TP", "FP", "FN", "TN", "MCC")})
            cells.append(f"{m['TP']}/{m['FP']}/{m['FN']}/{m['TN']} {m['MCC']:.2f}" if m["MCC"] is not None else "-")
        out.append(row)
        print(f"{r:8} {len(have):>3} {row['AUROC'] or 0:>6.3f}  " + "  ".join(f"{c:>22}" for c in cells))

    print(f"\n{'pair':16} {'n':>3} {'mean|d|':>8} {'max|d|':>7} {'flips@0.5':>9} {'spearman':>8}  instances with |d| >= 0.3")
    for a, b in itertools.combinations(runs, 2):
        both = [i for i in ids if runs[a][i] is not None and runs[b][i] is not None]
        if not both:
            continue
        d = {i: abs(runs[a][i] - runs[b][i]) for i in both}
        flips = [i for i in both if (runs[a][i] >= 0.5) != (runs[b][i] >= 0.5)]
        rho = spearman([runs[a][i] for i in both], [runs[b][i] for i in both])
        big = [f"{i}({runs[a][i]:.2f}->{runs[b][i]:.2f},y={labels[i]})" for i in both if d[i] >= 0.3]
        out.append({"kind": "pair", "run": f"{a} vs {b}", "n": len(both), "mean_abs_diff": sum(d.values()) / len(d),
                    "max_abs_diff": max(d.values()), "flips_t0.5": len(flips), "flipped": " ".join(flips),
                    "spearman": rho, "large_diffs": " ".join(big)})
        print(f"{a+' vs '+b:16} {len(both):>3} {sum(d.values())/len(d):>8.3f} {max(d.values()):>7.2f} {len(flips):>9} "
              f"{rho if rho is not None else float('nan'):>8.2f}  {' '.join(big)}")
    keys = sorted({k for o in out for k in o}, key=lambda k: (k not in ("kind", "run", "n"), k))
    with open(HERE / "noise_metrics.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    main()
