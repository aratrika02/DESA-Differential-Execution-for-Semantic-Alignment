"""Calibration of the drift score against the labels (A2 definitions, binary case).

The drift score s is read as the predicted probability of drift (y = 1).
  predicted class      1 if s >= 0.5 else 0
  confidence           max(s, 1 - s)
  ECE                  sum_b (n_b / N) |acc(b) - conf(b)| over B equal-width confidence bins (A2: B = 15)
  NLL                  -(1/N) sum log p(y_i), with p clipped to [eps, 1 - eps] because scores of exactly 0 or 1 occur
  Brier                (1/N) sum (s_i - y_i)^2
"""
from __future__ import annotations

import math

EPS = 1e-6


def calibration(scores: list[float], y: list[int], bins: int = 15) -> dict:
    n = len(scores)
    conf = [max(s, 1 - s) for s in scores]
    correct = [int((s >= 0.5) == bool(t)) for s, t in zip(scores, y)]
    ece = 0.0
    table = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, c in enumerate(conf) if (lo < c <= hi) or (b == 0 and c == lo)]
        if not idx:
            continue
        acc = sum(correct[i] for i in idx) / len(idx)
        cf = sum(conf[i] for i in idx) / len(idx)
        ece += len(idx) / n * abs(acc - cf)
        table.append({"bin": [round(lo, 4), round(hi, 4)], "n": len(idx), "accuracy": round(acc, 4), "confidence": round(cf, 4)})
    nll = -sum(math.log(min(max(s if t else 1 - s, EPS), 1 - EPS)) for s, t in zip(scores, y)) / n
    brier = sum((s - t) ** 2 for s, t in zip(scores, y)) / n
    return {"n": n, "bins": bins, "ece": round(ece, 4), "nll": round(nll, 4), "nll_eps": EPS,
            "brier": round(brier, 4), "reliability": table}
