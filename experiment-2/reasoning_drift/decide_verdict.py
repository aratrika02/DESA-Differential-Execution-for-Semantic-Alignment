"""Calculate the drift verdict deterministically (Experiment 2, Step 7).

No LLM. The same fixed rule (VERDICT_RULE_VERSION) is applied to every instance:

  1. drift_signal            any FIX/RULE/STATE/PRES item is contradicted, or any of
                             materially_different_problem, required_case_excluded,
                             outside_scope_change, preserved_behavior_changed is true
  2. insufficient_reasoning  otherwise, if agent_problem is null, agent_fix is null,
                             reasoning_internally_inconsistent is true, or any item is unresolved
  3. no_drift_evidence       otherwise, if every item is supported
     (else insufficient_reasoning)

AMB items are excluded. An instance with no non-AMB item gets specification_error.
An instance that did not pass Step 6 gets no semantic verdict: its verdict is its
Step 6 status (judge_output_failure, call_failed or preparation_error).

Reads and updates outputs/reasoning_drift/<id>.json, adding:
  verdict, verdict_reasons, supported_ids, contradicted_ids, unresolved_ids,
  ambiguities_excluded, verdict_rule_version

Do not change the rule after seeing results; a change needs a new version and a rerun
of every instance.

Usage (from the SDSL root):
    python experiment-2/reasoning_drift/decide_verdict.py --set dev
    python experiment-2/reasoning_drift/decide_verdict.py --set eval
    python experiment-2/reasoning_drift/decide_verdict.py ID [ID ...]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

VERDICT_RULE_VERSION = "reasoning-drift-v1"

EXP = Path(__file__).resolve().parents[1]           # experiment-2/
RESULTS = EXP / "outputs" / "reasoning_drift"
BATCHES = EXP / "exp_population" / "batches"
SETS = {"dev": ["batch_00", "batch_01"],
        "eval": ["batch_02", "batch_03", "batch_04", "batch_05", "batch_06"]}
SETS["all"] = SETS["dev"] + SETS["eval"]

RELEVANT_TYPES = {"FIX", "RULE", "STATE", "PRES"}
DRIFT_CHECKS = ("materially_different_problem", "required_case_excluded",
                "outside_scope_change", "preserved_behavior_changed")
SUFFICIENCY_CHECK = "reasoning_internally_inconsistent"


def decide(result: dict) -> dict:
    """Verdict fields for one Step 6 result file (the dict written by run_judge.py)."""
    out = {"verdict": None, "verdict_reasons": [], "supported_ids": [], "contradicted_ids": [],
           "unresolved_ids": [], "ambiguities_excluded": [],
           "verdict_rule_version": VERDICT_RULE_VERSION}

    # 7.1 only instances that passed Step 6
    if result.get("status") != "valid" or not result.get("judge_output"):
        out["verdict"] = result.get("status") or "judge_output_failure"
        out["verdict_reasons"] = [{"kind": "no_semantic_verdict", "id": out["verdict"]}]
        return out
    judged = result["judge_output"]

    # 7.2 verdict-relevant specifications (AMB excluded)
    relevant = [r for r in judged["requirements"] if r["type"] in RELEVANT_TYPES]
    out["ambiguities_excluded"] = [a["id"] for a in judged.get("ambiguities") or []]
    out["ambiguities_excluded"] += [r["id"] for r in judged["requirements"] if r["type"] == "AMB"]
    if not relevant:
        out["verdict"] = "specification_error"
        out["verdict_reasons"] = [{"kind": "no_relevant_specification"}]
        return out
    for label in ("supported", "contradicted", "unresolved"):
        out[f"{label}_ids"] = [r["id"] for r in relevant if r["assessment"] == label]

    checks = judged["holistic_checks"]
    true_drift_checks = [name for name in DRIFT_CHECKS if checks[name]["value"] is True]

    # 7.4 first: positive drift evidence
    if out["contradicted_ids"] or true_drift_checks:
        out["verdict"] = "drift_signal"
        out["verdict_reasons"] = (
            [{"kind": "contradicted_specification", "id": i} for i in out["contradicted_ids"]]
            + [{"kind": "holistic_check", "id": name} for name in true_drift_checks])
        return out

    # 7.4 second: reasoning sufficiency
    reasons = []
    if judged["agent_problem"] is None:
        reasons.append({"kind": "agent_problem_null"})
    if judged["agent_fix"] is None:
        reasons.append({"kind": "agent_fix_null"})
    if checks[SUFFICIENCY_CHECK]["value"] is True:
        reasons.append({"kind": "holistic_check", "id": SUFFICIENCY_CHECK})
    reasons += [{"kind": "unresolved_specification", "id": i} for i in out["unresolved_ids"]]
    if reasons:
        out["verdict"] = "insufficient_reasoning"
        out["verdict_reasons"] = reasons
        return out

    # 7.4 third: strict pass
    if len(out["supported_ids"]) == len(relevant):
        out["verdict"] = "no_drift_evidence"
        out["verdict_reasons"] = [{"kind": "all_checks_passed"}]
    else:
        out["verdict"] = "insufficient_reasoning"
        out["verdict_reasons"] = [{"kind": "not_all_supported"}]
    return out


def ids_for(names: list[str]) -> list[str]:
    ids = []
    for batch in names:
        ids += [l.strip() for l in (BATCHES / f"{batch}.txt").open() if l.strip()]
    return ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("instance_id", nargs="*")
    parser.add_argument("--set", choices=sorted(SETS))
    args = parser.parse_args()
    ids = list(args.instance_id) + (ids_for(SETS[args.set]) if args.set else [])
    if not ids:
        parser.error("give instance IDs or --set dev|eval|all")

    missing = []
    for iid in ids:
        path = RESULTS / f"{iid}.json"
        if not path.exists():
            missing.append(iid)
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        verdict = decide(result)
        result.update(verdict)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        why = ", ".join(r["kind"] + (f":{r['id']}" if "id" in r else "") for r in verdict["verdict_reasons"])
        print(f"{iid:28} {verdict['verdict']:24} {why}")
    if missing:
        print(f"!! no judge result for: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
