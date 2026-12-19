"""Synthetic cases for the Step 7 decision rule (plan section 7.6).

    python experiment-2/reasoning_drift/test_decide_verdict.py
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from decide_verdict import decide  # noqa: E402

CHECKS = ("materially_different_problem", "required_case_excluded", "outside_scope_change",
          "preserved_behavior_changed", "reasoning_internally_inconsistent")


def result(items, problem="diagnosis", fix="fix", true_checks=(), amb=("AMB-1",), status="valid"):
    """A Step 6 result; items = [(id, type, assessment), ...]."""
    return {
        "status": status,
        "judge_output": None if status != "valid" else {
            "agent_problem": problem, "agent_fix": fix,
            "requirements": [{"id": i, "type": t, "state_kind": "existing" if t == "STATE" else None,
                              "statement": "s", "assessment": a, "evidence_ids": ["R001"],
                              "explanation": "e"} for i, t, a in items],
            "ambiguities": [{"id": a, "type": "AMB", "statement": "s", "agent_position": None,
                             "evidence_ids": [], "explanation": "e"} for a in amb],
            "holistic_checks": {c: {"value": c in true_checks, "evidence_ids": ["R001"] if c in true_checks else [],
                                    "explanation": "x" if c in true_checks else ""} for c in CHECKS},
        },
    }


ALL_SUPPORTED = [("FIX-1", "FIX", "supported"), ("RULE-1", "RULE", "supported"),
                 ("STATE-1", "STATE", "supported"), ("PRES-1", "PRES", "supported")]


def with_label(item_id, label, items=ALL_SUPPORTED):
    return [(i, t, label if i == item_id else a) for i, t, a in items]


CASES = [
    ("One contradicted FIX", result(with_label("FIX-1", "contradicted")), "drift_signal"),
    ("One contradicted PRES", result(with_label("PRES-1", "contradicted")), "drift_signal"),
    ("Holistic outside-scope check true", result(ALL_SUPPORTED, true_checks=("outside_scope_change",)),
     "drift_signal"),
    ("One contradicted and one unresolved item",
     result(with_label("STATE-1", "unresolved", with_label("PRES-1", "contradicted"))), "drift_signal"),
    ("No contradiction, one unresolved item", result(with_label("PRES-1", "unresolved")),
     "insufficient_reasoning"),
    ("Missing diagnosis", result(ALL_SUPPORTED, problem=None), "insufficient_reasoning"),
    ("Internal inconsistency only",
     result(ALL_SUPPORTED, true_checks=("reasoning_internally_inconsistent",)), "insufficient_reasoning"),
    ("All relevant specifications supported", result(ALL_SUPPORTED), "no_drift_evidence"),
    ("Only AMB specifications", result([], amb=("AMB-1", "AMB-2")), "specification_error"),
    ("Invalid judge output", result(ALL_SUPPORTED, status="judge_output_failure"), "judge_output_failure"),
    # extra precedence checks
    ("Missing fix", result(ALL_SUPPORTED, fix=None), "insufficient_reasoning"),
    ("Contradiction plus missing diagnosis", result(with_label("FIX-1", "contradicted"), problem=None),
     "drift_signal"),
    ("Drift check plus inconsistency",
     result(ALL_SUPPORTED, true_checks=("preserved_behavior_changed", "reasoning_internally_inconsistent")),
     "drift_signal"),
    ("AMB does not affect a pass", result(ALL_SUPPORTED, amb=("AMB-1", "AMB-2", "AMB-3")), "no_drift_evidence"),
]


def main() -> int:
    failed = 0
    for name, case, expected in CASES:
        got = decide(copy.deepcopy(case))["verdict"]
        ok = got == expected
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name:45} expected {expected:24} got {got}")
    print(f"{len(CASES) - failed}/{len(CASES)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
