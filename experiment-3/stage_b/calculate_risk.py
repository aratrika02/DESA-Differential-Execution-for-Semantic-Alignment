"""Stage B, Step 3: deterministic drift-risk aggregation (no LLM).

    R(P) = sum_i p_i * (1 - q_i),  q_i = 1 SATISFIED, 0 VIOLATED
p_i are the Stage A posteriors (stage_a_output.json). calculate_risk() is the
handoff's function (Section 7), unchanged; with SATISFIED/VIOLATED only there
are no UNKNOWNs, so risk = risk_lower = risk_upper.

    python experiment-3/stage_b/calculate_risk.py --batch 00
Writes outputs/stage_b/<id>/stage_b_output_no_obligations.json.
"""

from __future__ import annotations

import argparse

from common_b import b_dir, batch_ids, out_file, read_json, stage_a_dir, write_json


def calculate_risk(hypotheses, judgments):
    # hypotheses: [{"id": "H1", "posterior": 0.8}, ...]
    # judgments: {"H1": "VIOLATED", "H2": "SATISFIED", ...}
    expected = {h["id"] for h in hypotheses}
    if set(judgments) != expected:
        raise ValueError("Missing or extra hypothesis judgments")
    if abs(sum(h["posterior"] for h in hypotheses) - 1.0) > 1e-6:
        raise ValueError("Stage A weights must sum to 1")

    lower = 0.0
    unknown = 0.0
    for h in hypotheses:
        status = judgments[h["id"]]
        if status == "VIOLATED":
            lower += h["posterior"]
        elif status == "UNKNOWN":
            unknown += h["posterior"]
        elif status != "SATISFIED":
            raise ValueError(f"Invalid status: {status}")

    upper = min(1.0, lower + unknown)
    return {
        "risk": lower if unknown == 0 else None,
        "risk_lower": lower,
        "risk_upper": upper,
        "unresolved_weight": unknown,
    }


def run_one(iid: str, save_as: str | None = None) -> str:
    d = b_dir(iid)
    jud = read_json(out_file(d, "hypothesis_judgments_no_obligations.json", save_as))
    stage_a = read_json(stage_a_dir(iid) / "stage_a_output.json")
    hyps = [{"id": h["id"], "posterior": h["posterior"]} for h in stage_a["hypotheses"]]
    rec = {"instance_id": iid, "patch_id": jud.get("patch_id", "openhands"), "variant": "no_obligations",
           "behaviors_file": "patch_behaviors.json",
           "judgments_file": "hypothesis_judgments_no_obligations.json"}
    if jud["status"] != "ok":
        rec.update(status=jud["status"], risk=None)
        write_json(out_file(d, "stage_b_output_no_obligations.json", save_as), rec)
        return f"no risk ({jud['status']})"
    judgments = {j["hypothesis_id"]: j["judgment"] for j in jud["judgments"]}
    result = calculate_risk(hyps, judgments)
    rec.update(status="ok",
               hypotheses=[{"id": h["id"], "p_i": h["posterior"], "judgment": judgments[h["id"]],
                            "q_i": 1 if judgments[h["id"]] == "SATISFIED" else 0} for h in hyps],
               **result)
    write_json(out_file(d, "stage_b_output_no_obligations.json", save_as), rec)
    parts = ", ".join(f"{h['id']} p={h['p_i']:.2f} {h['judgment'][0]}" for h in rec["hypotheses"])
    return f"R(P) = {result['risk']:.3f}  [{parts}]"


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--save-as", help="read/write dev_versions/*_NAME.json")
    args = parser.parse_args()
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, args.save_as)}")


if __name__ == "__main__":
    main()
