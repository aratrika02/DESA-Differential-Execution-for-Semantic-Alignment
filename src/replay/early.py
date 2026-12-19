"""Replay of the early experiments (report Section 3.2) and of the fault-localization table (Section 4.5).

Exp 1: AUROC of the intent gap y_hat (gold vs candidate) against y on the 17 failing patches (batches 01-04),
       from experiment-1/y_vs_yhat/joined.csv (per-instance y and y_hat).
Exp 2: one DeepSeek judge per input condition on the 16 evaluation instances; flag = drift_signal or
       insufficient_reasoning (experiment-2 README); MCC per condition from the per-instance verdict files.
         A reasoning_drift (reasoning, spec by spec)   B reasoning_direct   C reasoning_patch (A + patch + base code)
         D reasoning_evidence (C + static evidence)    E evidence_only (D without reasoning)
Localization: fault localizer (DeepSeek V4.1 Flash, reasoning off, reproduction hints) against the functions gold and
       the candidate change, from fault_loc_eval/eval_deepseek_off_hints_b00_10/compare.csv.
"""
from __future__ import annotations

import statistics

from src.replay.common import auroc, batch_ids, confusion, read_csv, read_json

EXP2 = {"A": "reasoning_drift", "B": "reasoning_direct", "C": "reasoning_patch", "D": "reasoning_evidence",
        "E": "evidence_only"}


def exp1() -> dict:
    rows = read_csv("experiment-1/y_vs_yhat/joined.csv")
    s = [float(r["yhat"]) for r in rows]
    y = [int(r["y"]) for r in rows]
    return {"n": len(rows), "drift": sum(y), "auroc_yhat": auroc(s, y)}


def exp2() -> dict:
    labels = read_json("experiment-2/outputs/eval_labels.json")
    ids = batch_ids("experiment-2/exp_population/batches", 2, 6)      # eval split; batches 00-01 were dev
    y = [1 if labels[i] == "misaligned" else 0 for i in ids]
    out = {"n": len(ids), "drift": sum(y)}
    for k, d in EXP2.items():
        p = [read_json(f"experiment-2/outputs/{d}/{i}.json").get("verdict") in ("drift_signal", "insufficient_reasoning")
             for i in ids]
        out[k] = confusion(p, y)
    return out


def localization() -> dict:
    rows = read_csv("fault_loc_eval/eval_deepseek_off_hints_b00_10/compare.csv")
    ag = [r for r in rows if r["predictor"] == "agent" and r["target"] == "gold"]
    cand = [r for r in rows if r["predictor"] == "candidate" and r["target"] == "gold"]
    num = lambda k: [float(r[k]) for r in ag if r[k] not in ("", "None")]
    nf = [int(r["n_pred_funcs"]) for r in ag]
    return {"instances": len(ag),
            "returns_gold_file": sum(r["file_match"] == "True" for r in ag),
            "returns_gold_function": sum(r["func_hit"] == "True" for r in ag),
            "mean_recall_gold_functions": statistics.mean(num("func_recall")),
            "mean_precision_gold_functions": statistics.mean(num("func_precision")),
            "functions_returned_median": statistics.median(nf),
            "functions_returned_median_high": statistics.median_high(nf),
            "candidate_edits_gold_function": sum(r["func_hit"] == "True" for r in cand)}


def run() -> dict:
    return {"exp1": exp1(), "exp2": exp2(), "localization": localization()}
