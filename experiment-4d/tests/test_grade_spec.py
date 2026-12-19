import sys
from pathlib import Path

HERE = Path(__file__).resolve()
for p in (HERE.parents[1] / "part_b", HERE.parents[2] / "experiment-3" / "stage_a", HERE.parents[2]):
    sys.path.insert(0, str(p))
import grade_spec as gs  # noqa: E402

SPEC = {"preconditions": [{"id": "PRE-1", "statement": "empty file loaded"}],
        "postconditions": [{"id": "POST-1", "given": ["PRE-1"], "statement": "returns no settings"}],
        "invariants": [{"id": "INV-1", "statement": "missing file raises"}]}
EV = {"B1", "R1", "PATCH"}


def g(i, p, ev=("B1",)):
    return {"item_id": i, "p_violated": p, "reason": "r", "evidence_ids": list(ev)}


def test_spec_format_shows_given_and_no_quotes():
    t = gs.format_spec(SPEC)
    assert "POST-1 (given PRE-1): returns no settings" in t and "INV-1: missing file raises" in t


def test_validate_and_scores_use_max():
    items = gs.graded_ids(SPEC)
    errs, grades = gs.validate({"grades": [g("POST-1", 0.1), g("INV-1", 0.9, ("R1", "PATCH"))]}, items, EV)
    assert errs == []
    s = gs.scores(grades)
    assert s == {"main": 0.9, "fix": 0.1, "preservation": 0.9, "side_effects": None, "argmax_items": ["INV-1"]}


def test_validate_errors():
    items = gs.graded_ids(SPEC)
    assert gs.validate({"grades": [g("POST-1", 0.35), g("INV-1", 0.05)]}, items, EV)[0] == []
    errs = gs.validate({"grades": [g("POST-1", 0.35), g("PRE-1", 0.1), g("POST-1", 1.2, ("B7",))]}, items, EV)[0]
    for frag in ("unknown item_id", "duplicate grade", "in [0, 1]", "unknown evidence ids",
                 "missing grades for ['INV-1']"):
        assert any(frag in e for e in errs), frag


def test_other_behaviors_harm_only_when_uncovered_and_counts_in_main():
    items = gs.graded_ids(SPEC)
    pb = {"behaviors": [{"id": "B1", "compared_to_before": "changed"}, {"id": "B2", "compared_to_before": "unchanged"},
                        {"id": "B3", "compared_to_before": "new"}]}
    assert gs.changed_behavior_ids(pb) == ["B1", "B3"]
    ans = {"other_behaviors": [{"behavior_id": "B1", "covered_by": ["POST-1"], "p_unrequested_harm": 0.4, "reason": "r"},
                               {"behavior_id": "B3", "covered_by": [], "p_unrequested_harm": 0.7, "reason": "r"}]}
    errs, other = gs.validate_other(ans, ["B1", "B3"], items)
    assert errs == [] and other[0]["p_unrequested_harm"] is None and other[1]["p_unrequested_harm"] == 0.7
    s = gs.scores([g("POST-1", 0.1), g("INV-1", 0.2)], other)
    assert s["main"] == 0.7 and s["side_effects"] == 0.7 and s["argmax_items"] == ["B3"]
    bad = {"other_behaviors": [{"behavior_id": "B3", "covered_by": [], "p_unrequested_harm": None, "reason": "r"},
                               {"behavior_id": "B2", "covered_by": ["PRE-1"], "reason": "r"}]}
    errs = gs.validate_other(bad, ["B1", "B3"], items)[0]
    for frag in ("must be a number", "unexpected behavior_id", "missing entries for ['B1']"):
        assert any(frag in e for e in errs), frag
