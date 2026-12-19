"""Stage 3: placements, rule verdict, the judge's validation and both-order
consistency, packet anonymity, firewalls and patch independence."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from scope_analysis.stage1.llm import LLMSettings
from scope_analysis.stage3 import firewall as fw3
from scope_analysis.stage3.judge import JUDGE_SYSTEM, judge, judge_prompt, validate
from scope_analysis.stage3.packet import render_patch
from scope_analysis.stage3.pipeline import run_alignment, run_summary
from scope_analysis.stage3.rules import rule_verdict
from scope_analysis.stage3.summary import issue_scope, patch_scope

IID = "ex__pkg-3"


def sid(qname: str, role: str = "method", kind: str = "function") -> str:
    module = "pkg.m"
    container = qname.rsplit(".", 1)[0]
    return f"{module}|{container}|{qname}|{kind}|{role}|0"


def entry(qname, items, role="method", kind="function", confidence="possible"):
    return {"stable_id": sid(qname, role, kind), "qname": qname, "definition_role": role,
            "file": "pkg/m.py", "item_ids": items, "confidence": confidence}


EXPECTED = {
    "summary": "setter loses values mode",
    "required_behaviors": [{"id": "REQ-1", "statement": "keep values mode", "explicitness": "explicit"},
                           {"id": "OUT-1", "statement": "returns dicts", "explicitness": "explicit"}],
    "trigger_conditions": [{"id": "TRIG-1", "statement": "assigning a values query",
                            "explicitness": "explicit"}],
    "preservation_requirements": [{"id": "PRES-1", "statement": "normal querysets unchanged",
                                   "explicitness": "inferred"}],
    "observed_failures": [],
    "likely_implementation_locations": [entry("pkg.m.QS.setq", ["REQ-1", "TRIG-1"]),
                                        entry("pkg.m.Iter", ["OUT-1"], role="class", kind="class")],
    "allowed_supporting_scope": [],
    "required_surfaces": [],
    "protected_scope": [entry("pkg.m.QS.setq", ["PRES-1"]), entry("pkg.m.helper", ["PRES-1"],
                                                                  role="function")],
    "symptom_sites": [],
    "alternative_implementation_locations": [],
    "conditional_changes": [],
    "ambiguities": [],
    "unresolved_requirements": [],
}
RETRIEVAL = {"candidates": [{"stable_id": sid("pkg.m.QS.other")}],
             "identifiers": [{"text": "self.lhs.prep_value", "kinds": ["dotted"]}]}


def site(qname, role="method", change="modified", kind="definition", container_kind="class",
         public=True, referenced_from=None):
    container = qname.rsplit(".", 1)[0]
    out = {"id": sid(qname, role, "class" if role == "class" else "function"), "kind": kind,
           "qname": qname, "definition_role": role,
           "definition_kind": "class" if role == "class" else "function", "change": change,
           "behavioural": True, "facets": ["body"], "file": "pkg/m.py",
           "placement": {"module": "pkg.m", "container": container,
                         "container_kind": container_kind}, "public": public}
    if referenced_from is not None:
        out["referenced_from"] = referenced_from
    return out


def profile(sites, conditions, effects=None, state=None, per_site=None, call_graph="available",
            gaps=None):
    return {
        "edit_footprint": {"sites": sites, "files": [], "counts": {}},
        "change_conditions": [{"site": s["id"], "symbol": s["qname"], "file": "pkg/m.py",
                               "change_condition": conditions.get(s["qname"], "unconditional"),
                               "reason": "", "new_conditions": [], "removed_conditions": []}
                              for s in sites],
        "behavioral_effects": effects or [],
        "state_changes": state or [],
        "contract_changes": [],
        "exposure_surface": {"per_site": per_site or [], "attribute_users": [], "breadth": {
            "direct_callers": 0, "upstream_within_3": 0, "public_definitions_touched": 1}},
        "coverage": {"call_graph": call_graph, "gaps": gaps or []},
    }


def per(s, callers=(), callees=(), overrides=()):
    def listed(items):
        return {"count": len(items), "items": [{"qname": q, "confidence": "possible"} for q in items],
                "truncated": False}
    return {"site": s["id"], "symbol": s["qname"], "public": True, "callers": listed(callers),
            "upstream": listed([]), "callees": listed(callees), "overrides": list(overrides)}


ISSUE = issue_scope(EXPECTED, {}, RETRIEVAL)


def placements(prof):
    return {e["qname"]: e["placement"] for e in patch_scope(ISSUE, prof)["edits"]}


# ---- placements -----------------------------------------------------------------------

def test_placements_cover_every_kind():
    setq = site("pkg.m.QS.setq")
    nested = site("pkg.m.QS.setq.inner", role="nested_function", container_kind="function")
    member = site("pkg.m.Iter.__iter__")
    caller = site("pkg.m.QS.uses", )
    named = site("pkg.m.Field.prep_value")
    retrieved = site("pkg.m.QS.other")
    lonely = site("pkg.m.Other.unrelated")
    new = site("pkg.m.new_helper", role="function", change="added", container_kind="module",
               referenced_from={"hits": [{"qname": "pkg.m.QS.setq", "stable_id": setq["id"],
                                          "usage": "call", "confidence": "possible"}]})
    orphan = site("pkg.m.orphan", role="function", change="added", container_kind="module",
                  referenced_from={"hits": []})
    sites = [setq, nested, member, caller, named, retrieved, lonely, new, orphan]
    got = placements(profile(sites, {}, per_site=[per(caller, callees=["pkg.m.QS.setq"])]))
    assert got == {
        "pkg.m.QS.setq": "in_scope", "pkg.m.QS.setq.inner": "in_scope_nested",
        "pkg.m.Iter.__iter__": "connected", "pkg.m.QS.uses": "connected",
        "pkg.m.Field.prep_value": "outside_but_issue_linked",
        "pkg.m.QS.other": "outside_but_issue_linked", "pkg.m.Other.unrelated": "outside_unlinked",
        "pkg.m.new_helper": "new_code_supporting", "pkg.m.orphan": "new_code_unlinked",
    }


def test_requirement_covered_through_a_call_link():
    callee = site("pkg.m.QS.build")             # not a location, but called by setq
    summary = patch_scope(ISSUE, profile([callee], {}, per_site=[per(callee, callers=["pkg.m.QS.setq"])]))
    assert summary["requirements_reached"]["REQ-1"] == ["E1 (via call)"]


# ---- rule verdict ------------------------------------------------------------------------

def _summary(sites, conditions=None, **kw):
    return patch_scope(ISSUE, profile(sites, conditions or {}, **kw))


def test_rule_prefers_less_extra_scope_and_reports_slight_as_both_aligned():
    gold = _summary([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"})
    cand = _summary([site("pkg.m.QS.setq"), site("pkg.m.Other.unrelated")],
                    {"pkg.m.QS.setq": "new_condition"})
    r = rule_verdict(ISSUE, gold, cand)
    assert (r["verdict"], r["margin"]) == ("gold_more_aligned", "clear")
    cand2 = _summary([site("pkg.m.QS.setq"), site("pkg.m.helper", role="function",
                                                   container_kind="module")],
                     {"pkg.m.QS.setq": "new_condition"})
    r = rule_verdict(ISSUE, gold, cand2)                        # protected-only, 0.5
    assert (r["verdict"], r["margin"]) == ("gold_more_aligned", "slight")


def test_rule_has_three_verdicts_and_records_weak_references_as_notes():
    same = _summary([site("pkg.m.QS.setq")])
    r = rule_verdict(ISSUE, same, copy.deepcopy(same))      # same places, differ in how
    assert r["verdict"] == "both_aligned" and "same locations" in r["reason"]
    outside = _summary([site("pkg.m.Field.prep_value")])
    r = rule_verdict(ISSUE, outside, copy.deepcopy(outside))
    assert r["verdict"] == "both_aligned" and "weak reference" in r["reason"]
    blind = _summary([site("pkg.m.QS.setq"), site("pkg.m.QS.uses")], call_graph="not_run")
    r = rule_verdict(ISSUE, same, blind)
    assert r["verdict"] in {"both_aligned", "gold_more_aligned", "candidate_more_aligned"}
    assert "call graph" in r["reason"]


def test_rule_coverage_counts_req_items_not_outcomes():
    gold = _summary([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"})
    cand = _summary([site("pkg.m.QS.setq"), site("pkg.m.Iter", role="class", container_kind="module")],
                    {"pkg.m.QS.setq": "new_condition", "pkg.m.Iter": "class_definition"})
    r = rule_verdict(ISSUE, gold, cand)
    assert r["coverage"]["gold"] == r["coverage"]["candidate"] == {"REQ-1": True}


# ---- judge -------------------------------------------------------------------------------

@dataclass
class _Resp:
    text: str
    cached: bool = False


class Judge:
    """Stub model.  `answers` maps the first patch's edit count -> verdict, so the
    stub can answer consistently (or not) across the two orders."""

    def __init__(self, decide):
        self.decide = decide
        self.prompts = []

    def __call__(self, prompt, *, system, variant=None, **kw):
        self.prompts.append(prompt)
        a_edits = prompt.split("PATCH B SCOPE")[0].count("\n  A.E")
        verdict, margin = self.decide(a_edits, variant)
        return _Resp(json.dumps({
            "coverage": {"A": {"REQ-1": "covered"}, "B": {"REQ-1": "covered"}},
            "extra_scope": {"A": [], "B": []}, "verdict": verdict, "margin": margin,
            "reasons": [{"text": "r", "ids": ["REQ-1", "A.E1"]}]}))


def _pair():
    gold = _summary([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"})
    cand = _summary([site("pkg.m.QS.setq"), site("pkg.m.Other.unrelated")],
                    {"pkg.m.QS.setq": "new_condition"})
    return {"gold": gold, "candidate": cand}


def settings(tmp_path):
    return LLMSettings(model="stub", cache_dir=tmp_path / "llm", force=True)


def test_judge_maps_both_orders_back_to_arms(tmp_path):
    # the smaller patch (1 edit) is "more aligned" whichever letter it gets
    stub = Judge(lambda a_edits, v: ("A_more_aligned" if a_edits == 1 else "B_more_aligned", "clear"))
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=stub)
    assert out["verdict"] == "gold_more_aligned" and out["agreement"] == "agree"
    assert [r["verdict_as_arms"] for r in out["runs"]] == ["gold_more_aligned"] * 2


def test_order_disagreement_and_slight_margin(tmp_path):
    first_letter = Judge(lambda a_edits, v: ("A_more_aligned", "clear"))      # always prefers A
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=first_letter)
    # +2 then -2: a real split -> a third call settles it
    assert out["agreement"] == "opposite_adjudicated" and len(first_letter.prompts) == 3
    assert "Two earlier reviews" in first_letter.prompts[-1]
    assert out["verdict"] in {"gold_more_aligned", "candidate_more_aligned"}
    slight = Judge(lambda a_edits, v: ("A_more_aligned" if a_edits == 1 else "B_more_aligned", "slight"))
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=slight)    # +1, +1: any lean wins
    assert (out["verdict"], out["margin"]) == ("gold_more_aligned", "slight")


def test_invalid_ids_are_rejected_after_one_repair(tmp_path):
    class Bad(Judge):
        def __call__(self, prompt, *, system, variant=None, **kw):
            self.prompts.append(prompt)
            return _Resp(json.dumps({"coverage": {}, "extra_scope": {}, "verdict": "A_more_aligned",
                                     "margin": "clear", "reasons": [{"text": "r", "ids": ["Z.E9"]}]}))
    stub = Bad(None)
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=stub)
    assert out["verdict"] == "both_aligned" and out["agreement"] == "no_valid_answer"
    assert len(stub.prompts) == 8               # 2 orders x (1 + repair) x (first try + fresh retry)
    raw = {"verdict": "both_aligned", "coverage": {"A": {"REQ-1": "covered", "OUT-1": "covered"}, "B": {}},
           "extra_scope": {"A": [], "B": []}, "reasons": [{"text": "r", "ids": ["L1"]}]}
    pair = _pair()
    _, errors = validate(raw, ISSUE, pair["gold"], pair["candidate"])
    assert any("missing" in e for e in errors)                  # B has no REQ-1
    assert any("unknown requirements ['OUT-1']" in e for e in errors)   # OUT items are not scored


def test_packet_never_names_the_arms():
    pair = _pair()
    text = judge_prompt(ISSUE, pair["gold"], pair["candidate"]) + JUDGE_SYSTEM
    for word in ("gold", "candidate"):
        assert word not in text.lower()
    assert "A.E1" in text and "B.E2" in text and render_patch(pair["gold"], "B").startswith("PATCH B")


# ---- pipeline, firewalls, independence ------------------------------------------------

def make_project(root: Path, gold_profile: dict, cand_profile: dict) -> Path:
    scope = root / "outputs" / "scope" / IID
    for arm, prof in (("gold", gold_profile), ("candidate", cand_profile)):
        (scope / arm).mkdir(parents=True)
        (scope / arm / "scope_profile.json").write_text(json.dumps(prof))
    for name, payload in (("expected_scope.json", EXPECTED), ("issue_spec.json", {}),
                          ("issue_grounding.json", {}), ("retrieval.json", RETRIEVAL)):
        (scope / name).write_text(json.dumps(payload))
    for rel in (f"work/{IID}/gold/pkg/m.py", "cache/scope/issues.jsonl",
                f"outputs/static/{IID}/gold/stage0_scope.json", f"outputs/results/{IID}/report.json"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("SECRET")
    return root


def test_same_patch_in_either_arm_gives_identical_summaries(tmp_path):
    prof = profile([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"})
    root = make_project(tmp_path / "p", prof, copy.deepcopy(prof))
    a = run_summary(IID, "gold", project_root=root)["summary"]
    b = run_summary(IID, "candidate", project_root=root)["summary"]
    assert a == b
    result = run_alignment(IID, project_root=root, mode="deterministic")["alignment"]
    assert result["verdict"] == "both_aligned" and result["verdict_source"] == "rule"


def test_candidate_summary_ignores_the_gold_patch(tmp_path):
    cand = profile([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"})
    root1 = make_project(tmp_path / "a", profile([site("pkg.m.Other.unrelated")], {}), cand)
    root2 = make_project(tmp_path / "b", profile([site("pkg.m.QS.setq")], {}), copy.deepcopy(cand))
    s1 = run_summary(IID, "candidate", project_root=root1)["summary"]
    s2 = run_summary(IID, "candidate", project_root=root2)["summary"]
    assert s1 == s2


def test_stage3_firewalls(tmp_path):
    prof = profile([site("pkg.m.QS.setq")], {})
    root = make_project(tmp_path / "p", prof, prof)
    scope = root / "outputs" / "scope" / IID
    with fw3.SummaryFirewall(root, IID, arm="gold"):
        (scope / "gold" / "scope_profile.json").read_text()
        (scope / "expected_scope.json").read_text()
        for forbidden in (scope / "candidate" / "scope_profile.json",
                          root / "work" / IID / "gold" / "pkg" / "m.py",
                          root / "cache" / "scope" / "issues.jsonl",
                          root / "outputs" / "static" / IID / "gold" / "stage0_scope.json",
                          root / "outputs" / "results" / IID / "report.json"):
            with pytest.raises(fw3.FirewallViolation):
                forbidden.read_text()
    run_summary(IID, "gold", project_root=root)
    run_summary(IID, "candidate", project_root=root)
    with fw3.JudgeFirewall(root, IID):
        (scope / "gold" / "scope_summary.json").read_text()
        for forbidden in (scope / "gold" / "scope_profile.json", scope / "expected_scope.json",
                          root / "work" / IID / "gold" / "pkg" / "m.py"):
            with pytest.raises(fw3.FirewallViolation):
                forbidden.read_text()


def test_first_answer_errors_are_kept_after_a_repair(tmp_path):
    class Fixed(Judge):
        def __call__(self, prompt, *, system, variant=None, **kw):
            self.prompts.append(prompt)
            if not variant or "repair" not in variant:
                return _Resp(json.dumps({"verdict": "both_aligned", "coverage": {},
                                         "extra_scope": {}, "reasons": []}))
            return super().__call__(prompt, system=system, variant=variant, **kw)
    stub = Fixed(lambda a_edits, v: ("A_more_aligned" if a_edits == 1 else "B_more_aligned", "clear"))
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=stub)
    assert out["verdict"] == "gold_more_aligned"
    for run in out["runs"]:
        assert run["repaired"] and run["first_errors"] and run["valid"]


def test_prompt_states_location_coverage_and_decision_order():
    assert "Coverage is about LOCATION, not correctness" in JUDGE_SYSTEM
    assert "Decide in this order" in JUDGE_SYSTEM
    pair = _pair()
    assert "reaches by location: REQ-1: A.E1" in judge_prompt(ISSUE, pair["gold"], pair["candidate"])


def test_outcomes_are_shown_as_context_not_scored():
    pair = _pair()
    text = judge_prompt(ISSUE, pair["gold"], pair["candidate"])
    assert "expected outcomes (what the requirements achieve; context, not scored)" in text
    assert "OUT-1: returns dicts" in text and "reaches by location: REQ-1: A.E1" in text
    assert "OUT-1:" not in text.split("reaches by location:")[1].split("\n")[0]


# ---- issue names in the patch's own code ----------------------------------------------

def test_feature_names_come_from_strong_identifiers_used_in_requirements():
    from scope_analysis.stage3.summary import feature_names
    idents = [{"name": "private-members", "kinds": ["option"], "strength": "strong"},
              {"name": "price", "kinds": ["keyword_argument"], "strength": "strong"},
              {"name": "Toy", "kinds": ["dotted"], "strength": "strong",
               "example_definition_only": True},
              {"name": "annotate", "kinds": ["call"], "strength": "weak"},
              {"name": "autoattribute", "kinds": ["option"], "strength": "strong"},
              {"name": "query", "kinds": ["dotted"], "strength": "strong"}]
    statements = ["The `:private-members:` option should accept arguments, with price and Toy",
                  "annotate is used on the query"]
    assert feature_names(idents, statements) == ["private-members"]


def test_edit_using_an_issue_name_is_marked_and_its_callers_linked():
    expected = copy.deepcopy(EXPECTED)
    expected["required_behaviors"][0]["statement"] = "the :private-members: option takes a list"
    retrieval = dict(RETRIEVAL, identifiers=[{"text": "private-members", "name": "private-members",
                                              "kinds": ["option"], "strength": "strong"}])
    issue = issue_scope(expected, {}, retrieval)
    assert issue["feature_names"] == ["private-members"]
    helper = site("pkg.m.merge", role="function", change="added", container_kind="module",
                  referenced_from={"hits": [{"stable_id": sid("pkg.m.QS.setq"),
                                             "qname": "pkg.m.QS.setq", "confidence": "possible"}]})
    caller = site("pkg.m.QS.setq")
    effects = [{"site": helper["id"], "added": [
                   {"kind": "call", "callee": "members.append", "arguments": "m",
                    "guards": [{"condition": "key in ('private-members', 'special-members')",
                                "sense": "loop_body"}]}], "removed": []},
               {"site": caller["id"], "added": [{"kind": "call", "callee": "merge",
                                                 "guards": []}], "removed": []}]
    summary = patch_scope(issue, profile([caller, helper], {"pkg.m.merge": "new_definition"},
                                         effects=effects))
    edits = {e["qname"]: e for e in summary["edits"]}
    assert edits["pkg.m.merge"]["uses_issue_names"] == ["private-members"]
    assert edits["pkg.m.merge"]["placement"] == "new_code_supporting"
    link = next(l for l in edits["pkg.m.QS.setq"]["links"] if l["type"] == "calls_new_code")
    assert link["edit"] == edits["pkg.m.merge"]["id"] and "private-members" in link["detail"]
    text = render_patch(summary, "A")
    assert "uses issue names: private-members" in text


def test_prompt_treats_same_locations_as_both_aligned_and_explains_issue_names():
    assert "differ only in HOW" in JUDGE_SYSTEM and "undetermined" not in JUDGE_SYSTEM
    assert "uses issue names" in JUDGE_SYSTEM and "calls_new_code" in JUDGE_SYSTEM


def test_judge_is_asked_even_when_no_patch_edits_a_listed_location(tmp_path):
    outside = profile([site("pkg.m.Field.prep_value")], {})
    root = make_project(tmp_path / "p", outside, copy.deepcopy(outside))
    run_summary(IID, "gold", project_root=root)
    run_summary(IID, "candidate", project_root=root)
    stub = Judge(lambda a_edits, v: ("A_more_aligned", "clear"))
    result = run_alignment(IID, project_root=root, mode="llm", settings=settings(tmp_path),
                           transport=stub)["alignment"]
    assert result["judge"] is not None and result["verdict_source"] == "judge"
    assert result["judge"]["agreement"] == "opposite_adjudicated"   # the stub always prefers A
    assert len(stub.prompts) == 3


# ---- v5: state is not "supporting"; same-set fact; always-on at trigger-only locations ---

def test_prompt_v5_keeps_new_state_extra_and_how_needs_the_same_set():
    assert "applies to functions only, not to state" in JUDGE_SYSTEM
    assert "New attributes added to an existing class" in JUDGE_SYSTEM
    assert "is NOT only \"how\"" in JUDGE_SYSTEM


def test_packet_states_whether_the_patches_change_the_same_locations():
    pair = _pair()
    text = judge_prompt(ISSUE, pair["gold"], pair["candidate"])
    assert "LOCATIONS CHANGED: A changes 1 definition(s), B changes 2; the same set: no" in text
    same = judge_prompt(ISSUE, pair["gold"], copy.deepcopy(pair["gold"]))
    assert "the same set: yes" in same


def test_always_on_change_at_a_trigger_only_location_is_extra_even_with_a_clear_trigger():
    expected = copy.deepcopy(EXPECTED)
    expected["conditional_changes"] = [{"stable_id": sid("pkg.m.QS.setq"),
                                        "change_allowed_for": ["REQ-1"],
                                        "trigger_items": ["TRIG-1"],
                                        "must_preserve": ["PRES-1"], "trigger_clear": True}]
    issue = issue_scope(expected, {}, RETRIEVAL)
    always = patch_scope(issue, profile([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "unconditional"}))
    guarded = patch_scope(issue, profile([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"}))
    existing = patch_scope(issue, profile([site("pkg.m.QS.setq")],
                                          {"pkg.m.QS.setq": "existing_condition"}))
    from scope_analysis.stage3.rules import extra_scope
    assert [i["weight"] for i in extra_scope(always)] == [0.5]
    assert extra_scope(guarded) == [] and extra_scope(existing) == []


# ---- averaging the two orderings ---------------------------------------------------------

def test_same_direction_with_different_margins_picks_that_patch(tmp_path):
    # gold has 1 edit: prefer the candidate, clearly when it is B, slightly when it is A
    def decide(a_edits, v):
        return ("B_more_aligned", "clear") if a_edits == 1 else ("A_more_aligned", "slight")
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=Judge(decide))
    assert out["scores"] == {"gold-candidate": -2, "candidate-gold": -1}
    assert out["verdict"] == "candidate_more_aligned" and out["agreement"] == "same_direction"
    assert out["adjudication"] is None


def test_two_slight_leans_for_gold_make_gold_more_aligned(tmp_path):
    def decide(a_edits, v):
        return ("A_more_aligned" if a_edits == 1 else "B_more_aligned", "slight")
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=Judge(decide))
    assert out["scores"] == {"gold-candidate": 1, "candidate-gold": 1}
    assert (out["verdict"], out["margin"], out["agreement"]) == \
        ("gold_more_aligned", "slight", "agree")


def test_one_slight_lean_and_a_tie_still_decides(tmp_path):
    # gold first: both_aligned (0); candidate first: candidate slight (-1)
    def decide(a_edits, v):
        return ("both_aligned", "clear") if a_edits == 1 else ("A_more_aligned", "slight")
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=Judge(decide))
    assert out["scores"] == {"gold-candidate": 0, "candidate-gold": -1}
    assert (out["verdict"], out["margin"]) == ("candidate_more_aligned", "slight")


def test_opposite_slight_leans_cancel_to_both_aligned(tmp_path):
    def decide(a_edits, v):
        return ("A_more_aligned", "slight")          # whoever is A: +1 then -1
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=Judge(decide))
    assert out["scores"] == {"gold-candidate": 1, "candidate-gold": -1}
    assert (out["verdict"], out["agreement"]) == ("both_aligned", "opposite_slight")
    assert out["adjudication"] is None


def test_verdict_and_margin_from_an_average():
    from scope_analysis.stage3.judge import margin_from, verdict_from
    assert [verdict_from(s) for s in (2, 1, 0.5, 0, -0.5, -1.5)] == [
        "gold_more_aligned", "gold_more_aligned", "gold_more_aligned", "both_aligned",
        "candidate_more_aligned", "candidate_more_aligned"]
    assert [margin_from(s) for s in (2, 1.5, 1, 0.5, 0, -2)] == [
        "clear", "clear", "slight", "slight", None, "clear"]


def test_a_failed_ordering_is_retried_then_the_other_decides(tmp_path):
    class HalfBad(Judge):
        def __call__(self, prompt, *, system, variant=None, **kw):
            if variant and variant.startswith("candidate-gold"):
                self.prompts.append(prompt)
                return _Resp(json.dumps({"verdict": "A_more_aligned", "margin": "clear",
                                         "coverage": {}, "extra_scope": {},
                                         "reasons": [{"text": "r", "ids": ["Z.E9"]}]}))
            return super().__call__(prompt, system=system, variant=variant, **kw)
    stub = HalfBad(lambda a_edits, v: ("A_more_aligned", "clear"))         # gold first: gold +2
    out = judge(ISSUE, _pair(), settings(tmp_path), transport=stub)
    assert out["agreement"] == "single_answer" and out["verdict"] == "gold_more_aligned"
    retried = [r for r in out["runs"] if r["retried"]]
    assert len(retried) == 1 and not retried[0]["valid"]


def test_review_labels_are_swapped_for_the_third_call():
    from scope_analysis.stage3.judge import swap_labels
    text = "Patch A adds A.E2 and A.S1; B's edit B.C3 is fine, so A_more_aligned"
    assert swap_labels(text) == "Patch B adds B.E2 and B.S1; A's edit A.C3 is fine, so B_more_aligned"
    assert swap_labels("REQ-1 and L2 and AMB-1") == "REQ-1 and L2 and AMB-1"


# ---- name-based calls, inheritance, class members, skipped parents, existing state ----

def test_call_found_by_name_connects_the_edit_and_reaches_the_requirement():
    callee = site("pkg.m.Query.set_empty")
    entry_ = per(callee)
    entry_["name_callers"] = {"count": 1, "truncated": False, "items": [
        {"qname": "pkg.m.QS.setq", "confidence": "possible", "call_form": "by_name"}]}
    summary = patch_scope(ISSUE, profile([callee], {}, per_site=[entry_]))
    [edit] = summary["edits"]
    assert edit["placement"] == "connected"
    assert edit["links"][0]["type"] == "called_by_name"
    assert summary["requirements_reached"]["REQ-1"] == ["E1 (via call)"]


def test_method_a_listed_class_inherits_reaches_that_class_items():
    parent = site("pkg.m.Base.__iter__")
    entry_ = per(parent)
    entry_["inherited_by"] = [{"qname": "pkg.m.Iter", "stable_id": sid("pkg.m.Iter", "class", "class"),
                               "relationship": "inherited_by", "confidence": "possible"}]
    summary = patch_scope(ISSUE, profile([parent], {}, per_site=[entry_]))
    [edit] = summary["edits"]
    assert edit["placement"] == "connected"
    assert summary["requirements_reached"]["OUT-1"] == ["E1 (via inheritance)"]


def test_new_method_of_a_listed_class_reaches_that_class_items():
    member = site("pkg.m.Iter.reduce", change="added", referenced_from={"hits": []})
    summary = patch_scope(ISSUE, profile([member], {"pkg.m.Iter.reduce": "new_definition"}))
    assert summary["requirements_reached"]["OUT-1"] == ["E1 (method of the listed class)"]


def test_skipped_parent_implementation_is_shown_and_counted_as_extra_scope():
    s = site("pkg.m.QS.setq")
    prof = profile([s], {"pkg.m.QS.setq": "new_condition"})
    prof["skipped_implementations"] = [{
        "site": s["id"], "symbol": s["qname"], "call": "super(Base, self).setq",
        "method": "setq", "skipped": [{"qname": "pkg.m.Mid.setq", "stable_id": "x"}],
        "confidence": "possible"}]
    cand = patch_scope(ISSUE, prof)
    gold = _summary([site("pkg.m.QS.setq")], {"pkg.m.QS.setq": "new_condition"})
    assert cand["edits"][0]["skips"] == ["pkg.m.Mid.setq"]
    assert "skips parent implementation(s): Mid.setq" in render_patch(cand, "B")
    r = rule_verdict(ISSUE, gold, cand)
    assert r["extra_score"]["candidate"] == 0.5
    assert "skips parent" in r["extra_scope"]["candidate"][0]["why"]


def test_existing_attribute_found_by_name_is_not_shown_as_unknown():
    s = site("pkg.m.QS.setq")
    state = [{"slot": "?.combined", "owner": None, "attribute": "combined",
              "owner_confidence": "weak", "exists_in_base": True,
              "owner_by_name": ["pkg.m.Query"], "changes": [{"site": s["id"], "guarded": False}],
              "users": {"definitions_by_confidence": {}, "hits": []}}]
    summary = patch_scope(ISSUE, profile([s], {}, state=state))
    text = render_patch(summary, "A")
    assert "existing attribute (unchanged code already sets self.combined in Query)" in text
    assert "NEW attribute" not in text
