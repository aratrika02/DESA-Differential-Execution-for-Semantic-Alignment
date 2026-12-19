"""J mechanics with a fake model: units, validation, order mapping, averaging, scores."""

import json
from types import SimpleNamespace

import pytest

from scope_analysis.stage1.llm import LLMSettings
from scope_scoring.judge import judge_pair, validate_pair
from scope_scoring.prompt import build_pair_prompt
from scope_scoring.score import compute, weighted
from scope_scoring.units import build_units


def _issue():
    return {
        "summary": "S", "requirements": [
            {"id": "REQ-1", "statement": "do the thing", "explicitness": "explicit"},
            {"id": "OUT-1", "statement": "outcome", "explicitness": "explicit"}],
        "triggers": [{"id": "TRIG-1", "statement": "when x", "explicitness": "explicit"}],
        "preservation": [], "failures": [], "ambiguities": [], "alternatives": [],
        "unresolved": [],
        "locations": [{"id": "L1", "qname": "m.C.f", "definition_role": "method",
                       "roles": {"likely_implementation": {"confidence": "definite",
                                                          "items": ["REQ-1"]}}}],
    }


def _edit(eid, site, placement="in_scope", condition="new_condition"):
    return {"id": eid, "kind": "definition", "site": site, "qname": site, "file": "m.py",
            "definition_role": "method", "change": "modified", "placement": placement,
            "location": "L1", "links": [], "uses_issue_names": [], "change_condition": condition,
            "new_conditions": [], "removed_conditions": [], "effects_added": [],
            "effects_removed": [], "effects_total": {"added": 0, "removed": 0},
            "reach": None, "public": False}


def _patch(edits, state=(), reached=None):
    return {"edits": list(edits), "state": list(state), "contracts": [], "gaps": [],
            "requirements_reached": reached or {}, "call_graph": "available",
            "breadth": {"direct_callers": 1, "upstream_within_3": 1,
                        "public_definitions_touched": 0}}


def _setup():
    issue = _issue()
    patches = {"gold": _patch([_edit("E1", "m.C.f")], reached={"REQ-1": ["E1"]}),
               "candidate": _patch([_edit("E1", "m.C.f"), _edit("E2", "m.D.g", "outside_unlinked")],
                                   reached={"REQ-1": ["E1"]})}
    return issue, patches, build_units(issue, patches)


def test_units_cover_requirements_and_both_patches():
    _, _, units = _setup()
    assert [(u["kind"], u["key"]) for u in units] == [
        ("requirement", "REQ-1"), ("change", "m.C.f"), ("change", "m.D.g")]
    assert units[0]["weight"] == 2
    assert units[2]["refs"] == {"gold": [], "candidate": ["E2"]}


def test_prompt_never_names_the_arms():
    issue, patches, units = _setup()
    for order in (("gold", "candidate"), ("candidate", "gold")):
        text = build_pair_prompt(issue, patches, units, order).lower()
        assert "gold" not in text and "candidate" not in text


def _answer(scores):
    return {"units": [{"id": uid, "A": {"score": a, "reason": "per L1"},
                       "B": {"score": b, "reason": "per L1"}} for uid, (a, b) in scores.items()]}


def test_validate_overrides_untouched_and_flags_errors():
    issue, patches, units = _setup()
    order = ("gold", "candidate")
    result, errors = validate_pair(_answer({"U1": (1, 1), "U2": (1, 1), "U3": (0.5, 0)}),
                                   issue, patches, units, order)
    assert not errors
    assert result["units"]["U3"]["A"]["score"] == 1.0          # gold does not touch U3
    assert result["overrides"]
    _, errors = validate_pair(_answer({"U1": (1, 0.3), "U2": (1, 1)}), issue, patches, units, order)
    assert any("0.3" in e for e in errors) and any("not scored" in e for e in errors)
    bad = _answer({"U1": (1, 1), "U2": (1, 1), "U3": (1, 0)})
    bad["units"][0]["A"]["reason"] = "see A.E9"
    _, errors = validate_pair(bad, issue, patches, units, order)
    assert any("unknown IDs" in e for e in errors)


def _fake(answers):
    """answers: {first arm shown: answer dict}; picks by the prompt's order."""
    calls = []

    def transport(prompt, *, variant=None, **_):
        calls.append(variant)
        first = "gold" if variant.startswith("gold") else "candidate"
        return SimpleNamespace(text=json.dumps(answers[first]), cached=False)
    return transport, calls


def test_orders_map_back_to_arms_and_average():
    issue, patches, units = _setup()
    # gold first: A=gold, B=candidate.  candidate first: A=candidate, B=gold.
    transport, calls = _fake({"gold": _answer({"U1": (1, 1), "U2": (1, 1), "U3": (1, 0)}),
                              "candidate": _answer({"U1": (1, 1), "U2": (1, 1), "U3": (0.5, 1)})})
    judged = judge_pair(issue, patches, units, LLMSettings(), transport=transport)
    assert judged["status"] == "ok" and len(calls) == 2
    assert judged["scores"]["U3"]["gold"] == 1.0
    assert judged["scores"]["U3"]["candidate"] == pytest.approx(0.25)
    assert judged["scores"]["U3"]["order_gap"] == pytest.approx(0.5)


def test_invalid_order_is_repaired_then_retried_then_dropped():
    issue, patches, units = _setup()
    transport, calls = _fake({"gold": {"units": []},
                              "candidate": _answer({"U1": (1, 1), "U2": (1, 1), "U3": (0, 1)})})
    judged = judge_pair(issue, patches, units, LLMSettings(), transport=transport)
    assert judged["status"] == "single_order"
    assert len(calls) == 5          # gold: first, repair, retry, retry-repair; candidate: one
    assert judged["scores"]["U3"] == {"gold": 1.0, "candidate": 0.0}


def test_weighted_scores():
    rows = [{"weight": 2, "gold": 1.0, "candidate": 1.0},
            {"weight": 1, "gold": 1.0, "candidate": 0.0},
            {"weight": 1, "gold": 0.5, "candidate": 1.0}]
    w = weighted(rows)
    assert w["pair"] == pytest.approx(1.5 / 4)
    assert w["max_diff"] == 1.0
    assert w["gold"] == pytest.approx(3.5 / 4) and w["candidate"] == pytest.approx(3 / 4)


def test_compute_reports_main_score_and_baselines():
    issue, patches, units = _setup()
    transport, _ = _fake({"gold": _answer({"U1": (1, 1), "U2": (1, 1), "U3": (1, 0)}),
                          "candidate": _answer({"U1": (1, 1), "U2": (1, 1), "U3": (0, 1)})})
    judged = judge_pair(issue, patches, units, LLMSettings(), transport=transport)
    d = {"units": [{"id": u["id"], "weight": u["weight"], "gold": 1.0, "candidate": 1.0}
                   for u in units]}
    alignment = {"verdict": "both_aligned", "judge": {"scores": {"a": 1, "b": 0}},
                 "rule": {"extra_score": {"gold": 0, "candidate": 1.0},
                          "covered": {"gold": 1, "candidate": 1}}}
    result = compute(judged, d, alignment)
    assert result["scope_pair"] == pytest.approx(1 / 4)
    assert result["d_pair"] == 0
    assert result["judge_abs_mean"] == pytest.approx(0.25)
    assert result["judge_flag"] == 0 and result["rule_extra_diff"] == 1.0


def test_type_annotation_only_changes_are_not_units():
    issue = _issue()
    hint_edit = _edit("E2", "m.D.g", "connected", "unconditional")
    hint = {"id": "C1", "kind": "return_annotation_changed", "symbol": "m.D.g",
            "detail": None, "public": True, "before": None, "after": "int", "edit": "E2"}
    real = {"id": "C2", "kind": "parameter_added", "symbol": "m.C.f", "detail": "x",
            "public": True, "before": None, "after": None, "edit": "E1"}
    gold = _patch([_edit("E1", "m.C.f"), hint_edit], reached={"REQ-1": ["E1"]})
    gold["contracts"] = [hint, real]
    patches = {"gold": gold, "candidate": _patch([_edit("E1", "m.C.f")], reached={"REQ-1": ["E1"]})}
    keys = [(u["kind"], u["key"]) for u in build_units(issue, patches)]
    assert ("change", "m.D.g") not in keys                       # hint-only edit dropped
    assert not any(k == "signature" and "annotation" in key for k, key in keys)
    assert ("signature", "parameter_added|m.C.f|x") in keys      # real contract kept
    hint_edit["effects_total"] = {"added": 1, "removed": 0}      # a runtime effect: keep it
    assert ("change", "m.D.g") in [(u["kind"], u["key"]) for u in build_units(issue, patches)]
