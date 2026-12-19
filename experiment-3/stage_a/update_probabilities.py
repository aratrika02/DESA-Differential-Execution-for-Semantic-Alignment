"""Stage A, Steps 3B/3C: deterministic probability update (no LLM).

    z_i     = log p_i(0) + lambda * sum_j r_ij
    p_i(1)  = exp(z_i) / sum_k exp(z_k)

update_probabilities() is the handoff's function (Section 6), unchanged.
Special cases (handoff): all scores zero -> no change; no evidence -> priors
kept and "no repository-grounded update" recorded. If evidence scoring failed,
priors are also kept and the failure is recorded.

    python experiment-3/stage_a/update_probabilities.py --batch 00

Needs hypotheses_initial.json and evidence_scores.json. Writes
outputs/stage_a/<id>/hypotheses_updated.json and stage_a_output.json.
"""

from __future__ import annotations

import argparse

import numpy as np

from common import batch_ids, instance_dir, load_config, read_json, write_json


def update_probabilities(priors, score_matrix, lam=0.25):
    priors = np.asarray(priors, dtype=float)
    scores = np.asarray(score_matrix, dtype=float)

    if priors.ndim != 1 or scores.ndim != 2:
        raise ValueError("Invalid input dimensions")

    if scores.shape[0] != len(priors):
        raise ValueError("Number of hypotheses does not match")

    if np.any(priors <= 0) or not np.isclose(priors.sum(), 1.0):
        raise ValueError("Priors must be positive and sum to 1")

    if not np.all(np.isin(scores, [-2, -1, 0, 1, 2])):
        raise ValueError("Invalid compatibility score")

    if lam < 0:
        raise ValueError("Lambda must be nonnegative")

    # Rows = hypotheses, columns = evidence items
    total_scores = scores.sum(axis=1)

    # Evidence-adjusted log weights
    z = np.log(priors) + lam * total_scores

    # Numerically stable softmax
    exp_z = np.exp(z - np.max(z))
    posteriors = exp_z / exp_z.sum()

    return posteriors


def run_one(iid: str, lam: float) -> str:
    d = instance_dir(iid)
    hyp_file = read_json(d / "hypotheses_initial.json")
    hyps = hyp_file["hypotheses"]
    if not hyps:
        return "skipped: no hypotheses"
    scores = read_json(d / "evidence_scores.json")
    priors = [h["prior"] for h in hyps]
    note, totals = None, [0] * len(hyps)
    if scores["status"] == "ok":
        matrix = np.asarray(scores["matrix"], dtype=float)
        assert scores["hypothesis_ids"] == [h["id"] for h in hyps], "hypothesis order mismatch"
        totals = [int(t) for t in matrix.sum(axis=1)]
        posteriors = update_probabilities(priors, matrix, lam)
        if not matrix.any():
            note = "all evidence scores are zero: no update"
    elif scores["status"] == "no_evidence":
        posteriors, note = np.asarray(priors), "no evidence retrieved: no repository-grounded update possible"
    else:
        posteriors, note = np.asarray(priors), f"evidence scoring {scores['status']}: priors kept, no update"
    updated = [{"id": h["id"], "description": h["description"], "prior": h["prior"],
                "aggregate_score": t, "posterior": float(p)}
               for h, t, p in zip(hyps, totals, posteriors)]
    write_json(d / "hypotheses_updated.json", {
        "instance_id": iid, "step": "A3BC_update", "lambda": lam, "K": len(hyps),
        "M": scores["M"], "evidence_scores_status": scores["status"], "note": note,
        "posterior_sum": float(sum(posteriors)), "hypotheses": updated})
    write_json(d / "stage_a_output.json", {
        "instance_id": iid,
        "hypotheses": [{"id": u["id"], "description": u["description"], "prior": u["prior"],
                        "posterior": u["posterior"], "obligation_ids": None} for u in updated],
        "evidence_file": "retrieved_evidence.json",
        "score_file": "evidence_scores.json",
        "obligations_file": None,  # Step 4 (obligations) not run in the B0 baseline
        "lambda": lam, "M": scores["M"], "note": note})
    shown = ", ".join(f"{u['id']} {u['prior']:.2f}->{u['posterior']:.2f} (sum r {u['aggregate_score']:+d})"
                      for u in updated)
    return shown + (f" [{note}]" if note else "")


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    lam = load_config()["update"]["lambda"]
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, lam)}")


if __name__ == "__main__":
    main()
