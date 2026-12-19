"""Experiment 4d metrics (no LLM).

    python experiment-4d/analysis/metrics_4d.py

Scores per instance (all 48, batches 00-10):
  exp4d     outputs/part_b/<id>/grades.json                                    scores.main (Qwen4-35B-A3B spec, DeepSeek grader)
  exp4c     experiment-4c/outputs/part_b/<id>/grades.json                      scores.main (Kimi K2.6 spec, DeepSeek grader)
  exp4b     experiment-4b/outputs/part_b/<id>/dev_versions/grades_deepseek.json scores.main (Opus 5.5 spec, DeepSeek grader)
  exp3b     experiment-3b/outputs/risk_summary.csv                             R_lambda0.15
Labels y: exp_population/labels.csv (copied from Experiment 4b / 3b).
A score >= t counts as a flag. Thresholds as in Experiment 4b (fixed 2026-11-17, before any 4c or 4d result):
t = 0.5 (main), 0.1, 0.4. Scores rounded to 6 decimals before AUROC (as in 3b and 4b).
Groups: all 48, the 31 shared with Experiment 3/4 (batches 00-06), the 17 new (batches 07-10, all y = 0:
no AUROC or recall there, only false alarms and the spread of scores).
Writes analysis/scores_4d.csv and analysis/metrics_4d.csv.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
THRESHOLDS = (0.5, 0.1, 0.4)
METHODS = ("exp4d", "exp4c", "exp4b", "exp3b")


def main_score(path: Path):
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    return None if d.get("status") != "ok" else round(d["scores"]["main"], 6)


def auroc(y, s):
    pos = [v for v, t in zip(s, y) if t == 1]
    neg = [v for v, t in zip(s, y) if t == 0]
    if not pos or not neg:
        return None
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def at_threshold(y, s, t):
    tp = sum(v >= t and c == 1 for v, c in zip(s, y))
    fp = sum(v >= t and c == 0 for v, c in zip(s, y))
    fn = sum(v < t and c == 1 for v, c in zip(s, y))
    tn = sum(v < t and c == 0 for v, c in zip(s, y))
    div = lambda a, b: a / b if b else None  # noqa: E731
    rec, spec = div(tp, tp + fn), div(tn, tn + fp)
    den = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {"TP": tp, "FP": fp, "FN": fn, "TN": tn, "precision": div(tp, tp + fp), "recall": rec,
            "specificity": spec, "balanced_acc": None if rec is None or spec is None else (rec + spec) / 2,
            "MCC": (tp * tn - fp * fn) / den if den else None}


def main() -> None:
    labels = {r["instance_id"]: r for r in csv.DictReader(open(EXP / "exp_population" / "labels.csv"))}
    r3b = {r["instance_id"]: round(float(r["R_lambda0.15"]), 6) if r["R_lambda0.15"] else None
           for r in csv.DictReader(open(ROOT / "experiment-3b" / "outputs" / "risk_summary.csv"))}
    rows = []
    for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")):
        for iid in f.read_text().split():
            d = EXP / "outputs" / "part_b" / iid
            rows.append({"instance_id": iid, "batch": f.stem, "group": "shared31" if f.stem <= "batch_06" else "new17",
                         "y": int(labels[iid]["y"]), "exp4d": main_score(d / "grades.json"),
                         "exp4c": main_score(ROOT / "experiment-4c" / "outputs" / "part_b" / iid / "grades.json"),
                         "exp4b": main_score(ROOT / "experiment-4b" / "outputs" / "part_b" / iid / "dev_versions"
                                             / "grades_deepseek.json"),
                         "exp3b": r3b.get(iid)})
    with open(EXP / "analysis" / "scores_4d.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    out = []
    for group in ("all48", "shared31", "new17"):
        sub = [r for r in rows if group == "all48" or r["group"] == group]
        for m in METHODS:
            have = [r for r in sub if r[m] is not None]
            missing = len(sub) - len(have)
            y, s = [r["y"] for r in have], [r[m] for r in have]
            clean = [v for v, c in zip(s, y) if c == 0]
            base = {"group": group, "method": m, "n": len(have), "missing": missing,
                    "n_drift": sum(y), "n_clean": len(y) - sum(y), "AUROC": auroc(y, s),
                    "median_score_clean": statistics.median(clean) if clean else None}
            for t in THRESHOLDS:
                out.append({**base, "t": t, **at_threshold(y, s, t)})
    with open(EXP / "analysis" / "metrics_4d.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)

    fmt = lambda v: "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))  # noqa: E731
    print(f"{'group':9} {'method':9} {'n':>3} {'miss':>4} {'AUROC':>5} {'t':>4}  TP/FP/FN/TN  rec  spec  MCC  medR_clean")
    for o in out:
        print(f"{o['group']:9} {o['method']:9} {o['n']:>3} {o['missing']:>4} {fmt(o['AUROC']):>5} {o['t']:>4}  "
              f"{o['TP']}/{o['FP']}/{o['FN']}/{o['TN']:<4} {fmt(o['recall']):>4} {fmt(o['specificity']):>5} "
              f"{fmt(o['MCC']):>4} {fmt(o['median_score_clean']):>5}")


if __name__ == "__main__":
    main()
