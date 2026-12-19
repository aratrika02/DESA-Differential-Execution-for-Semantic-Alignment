"""Stage 1C-E: grounding rules, expected-scope compilation, and the leakage test."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from scope_analysis.stage1 import firewall as fw
from scope_analysis.stage1.expected_scope import POLICY, compile_expected_scope
from scope_analysis.stage1.grounding import ground, named_symbols, validate_grounding
from scope_analysis.stage1.llm import LLMSettings
from scope_analysis.stage1.pipeline import (run_expected_scope, run_grounding, run_issue_spec,
                                            run_retrieval)
from scope_analysis.stage1.prompts import GROUNDING_SYSTEM
from scope_analysis.stage1.schema import IssueRecord, IssueSpec

IID = "ex__pkg-7"
ISSUE_TEXT = (
    "Assigning a pickled query loses values() mode\n"
    "When `QuerySet.query` is set to a query built with values(), iterating "
    "returns model instances instead of dicts. Normal querysets should keep "
    "returning instances.\n"
)
BASE_SOURCE = {
    "pkg/__init__.py": "",
    "pkg/query.py": (
        "class ValuesIterable:\n"
        "    def __iter__(self):\n"
        "        return iter([])\n"
        "\n"
        "class QuerySet:\n"
        "    def __init__(self):\n"
        "        self._iterable_class = None\n"
        "        self._query = None\n"
        "    @property\n"
        "    def query(self):\n"
        "        return self._query\n"
        "    @query.setter\n"
        "    def query(self, value):\n"
        "        self._query = value\n"
        "    def values(self, *fields):\n"
        "        clone = QuerySet()\n"
        "        clone._iterable_class = ValuesIterable\n"
        "        return clone\n"
    ),
}
SPEC_ANSWER = {
    "summary": "Assigning a values() query to QuerySet.query loses dict iteration.",
    "observed_failures": [{"id": "FAIL-1", "statement": "model instances are returned",
                           "evidence_quotes": ["returns model instances instead of dicts"],
                           "explicitness": "explicit"}],
    "requirements": [{"id": "REQ-1", "statement": "keep values() iteration after assignment",
                      "evidence_quotes": ["Assigning a pickled query loses values() mode"],
                      "explicitness": "explicit"}],
    "triggers": [{"id": "TRIG-1", "statement": "query built with values() is assigned",
                  "evidence_quotes": ["set to a query built with values()"],
                  "explicitness": "explicit"}],
    "expected_outcomes": [],
    "preservation_requirements": [{"id": "PRES-1", "statement": "normal querysets return instances",
                                   "evidence_quotes": ["Normal querysets should keep returning instances"],
                                   "explicitness": "explicit"}],
    "exclusions": [], "examples": [],
    "named_components": [{"text": "QuerySet.query", "kind": "property",
                          "evidence_quote": "When `QuerySet.query` is set"}],
    "ambiguities": [],
}


def label(prompt: str, qname_suffix: str, role: str) -> str:
    """The [C#] label the grounding prompt gives a candidate."""
    for number, qname, kind in re.findall(r"^\[C(\d+)\] (\S+)  \(([^,]+),", prompt, re.M):
        if qname.endswith(qname_suffix) and kind == role:
            return f"C{number}"
    raise AssertionError(f"no candidate {qname_suffix} ({role}) in the prompt")


@dataclass
class _Resp:
    text: str
    cached: bool = False
    seconds: float = 0.0


class Model:
    """Deterministic stand-in: answers the spec prompt, and grounds by
    picking listed candidates by name from the grounding prompt."""

    def __init__(self, grounding_answer=None):
        self.prompts: list[tuple[str, str]] = []
        self.grounding_answer = grounding_answer

    def __call__(self, prompt, *, system, **kwargs):
        self.prompts.append((system, prompt))
        if system != GROUNDING_SYSTEM:
            return _Resp(json.dumps(SPEC_ANSWER))
        if self.grounding_answer is not None:
            return _Resp(json.dumps(self.grounding_answer(prompt)))
        setter = label(prompt, "QuerySet.query", "property_setter")
        values = label(prompt, "QuerySet.values", "method")
        return _Resp(json.dumps({
            "items": [
                {"item_id": "REQ-1", "mappings": [
                    {"stable_id": setter, "role": "likely_implementation",
                     "relationship": "consumes_state", "confidence": "possible",
                     "reason": "the setter stores the assigned query", "evidence_lines": [12, 14]},
                    {"stable_id": values, "role": "allowed_supporting",
                     "relationship": "produces_state", "confidence": "weak",
                     "reason": "values() sets the iterable class", "evidence_lines": [0, 0]}]},
                {"item_id": "PRES-1", "mappings": [], "unresolved_reason": "no default path shown"},
            ],
            "alternatives": [{"item_id": "REQ-1", "options": [
                {"label": "fix the assignment boundary", "stable_ids": [setter], "rationale": "a"},
                {"label": "fix the state producer", "stable_ids": [values], "rationale": "b"}]}],
            "notes": "",
        }))


def make_project(root: Path, gold_text="GOLD", candidate_text="CANDIDATE") -> Path:
    base = root / "work" / IID / "base"
    for rel, text in BASE_SOURCE.items():
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_text(text)
    gitdir = root / "cache/repos/pkg.git/worktrees/base1"
    gitdir.mkdir(parents=True)
    (gitdir / "HEAD").write_text("abc1234def\n")
    (base / ".git").write_text(f"gitdir: {gitdir}\n")
    for arm, text in (("gold", gold_text), ("candidate", candidate_text)):
        arm_dir = root / "work" / IID / arm / "pkg"
        arm_dir.mkdir(parents=True, exist_ok=True)
        (arm_dir / "query.py").write_text(f"# {text}\n")
    (root / "work" / IID / "input_manifest.json").write_text('{"files_changed": ["SECRET"]}')
    (root / "input/profiles").mkdir(parents=True)
    (root / "input/profiles/pkg.yaml").write_text("repo: ex/pkg\npackage_roots: [pkg]\n")
    (root / "cache/scope").mkdir(parents=True, exist_ok=True)
    issue = IssueRecord(instance_id=IID, repo="ex/pkg", base_commit="abc1234",
                        problem_statement=ISSUE_TEXT)
    (root / "cache/scope/issues.jsonl").write_text(json.dumps(issue.model_dump()) + "\n")
    return root


def run_all(root: Path, model: Model, monkeypatch, force=False):
    import input.profile as profile_module
    monkeypatch.setattr(profile_module, "PROFILE_DIR", root / "input" / "profiles")
    settings = lambda: LLMSettings(cache_dir=Path("cache/scope/llm"), force=True)
    run_retrieval(IID, project_root=root)
    run_issue_spec(IID, project_root=root, settings=settings(), transport=model, force=force)
    run_grounding(IID, project_root=root, settings=settings(), transport=model, force=force)
    run_expected_scope(IID, project_root=root)
    out = root / "outputs" / "scope" / IID
    return {name: (out / name).read_bytes() for name in
            ("retrieval.json", "issue_spec.json", "issue_grounding.json", "expected_scope.json")}


def test_end_to_end_scope(tmp_path, monkeypatch):
    root = make_project(tmp_path / "proj")
    files = run_all(root, Model(), monkeypatch)
    scope = json.loads(files["expected_scope.json"])
    impl = scope["likely_implementation_locations"]
    assert [e["qname"] for e in impl] == ["pkg.query.QuerySet.query"]
    # The issue names QuerySet.query exactly: recorded as named_in_issue, but
    # the confidence stays the model's -- naming a symbol is not a mapping proof.
    assert impl[0]["confidence"] == "possible"
    assert impl[0]["named_in_issue"] is True
    assert impl[0]["definition_role"] == "property_setter"
    assert [e["qname"] for e in scope["allowed_supporting_scope"]] == ["pkg.query.QuerySet.values"]
    unresolved = {u["item_id"]: u["reason"] for u in scope["unresolved_requirements"]}
    assert set(unresolved) == {"TRIG-1", "PRES-1", "FAIL-1"}     # nothing silently grounded
    assert unresolved["PRES-1"] == "no default path shown"
    assert "did not connect" in unresolved["TRIG-1"]
    assert len(scope["alternative_implementation_locations"][0]["options"]) == 2
    assert scope["policy"] == POLICY and "must modify" not in files["expected_scope.json"].decode()
    grounding = json.loads(files["issue_grounding.json"])
    req = next(i for i in grounding["items"] if i["item_id"] == "REQ-1")
    setter = next(m for m in req["mappings"] if m["role"] == "likely_implementation")
    assert setter["evidence"]["text"].strip().startswith("@query.setter")
    assert setter["confidence_source"] == "model"
    assert setter["definition_role"] == "property_setter" and setter["named_in_issue"]
    named = {n["definition_role"] for n in grounding["named_symbols"]}
    assert named == {"property_getter", "property_setter"}


def test_stage1_is_unaffected_by_patches_and_never_reads_them(tmp_path, monkeypatch):
    root = make_project(tmp_path / "proj")
    first_model = Model()
    first = run_all(root, first_model, monkeypatch, force=True)

    # Swap gold and candidate, change both, remove gold, and plant patch-derived
    # evidence and test results where a careless reader might pick them up.
    work = root / "work" / IID
    shutil.move(str(work / "gold"), str(work / "tmp"))
    shutil.move(str(work / "candidate"), str(work / "gold"))
    shutil.move(str(work / "tmp"), str(work / "candidate"))
    (work / "candidate/pkg/query.py").write_text("# totally different candidate\n")
    shutil.rmtree(work / "gold")
    for rel in ("outputs/static/%s/gold/stage0_scope.json" % IID,
                "outputs/static/%s/base/codeql_facts.json" % IID,
                "outputs/results/%s/report.json" % IID):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text('{"FAIL_TO_PASS": ["test_x"]}')

    second_model = Model()
    second = run_all(root, second_model, monkeypatch, force=True)
    assert first == second                                      # byte-identical outputs
    assert first_model.prompts == second_model.prompts          # identical model inputs
    audit = json.loads((root / "outputs/scope" / IID / "firewall_audit.json").read_text())
    touched = " ".join(audit["files_accessed"])
    for forbidden in ("/gold", "/candidate", "input_manifest", "codeql_facts", "results"):
        assert forbidden not in touched
    for system, prompt in second_model.prompts:
        for marker in ("SECRET", "# GOLD", "# CANDIDATE", "totally different", "FAIL_TO_PASS"):
            assert marker not in prompt


def test_reading_a_patched_tree_inside_stage1_fails(tmp_path):
    root = make_project(tmp_path / "proj")
    with fw.Firewall(root, IID):
        with pytest.raises(fw.FirewallViolation):
            (root / "work" / IID / "gold/pkg/query.py").read_text()


# ---- grounding validation rules ------------------------------------------------

def _spec_and_retrieval(tmp_path, monkeypatch):
    root = make_project(tmp_path / "proj")
    run_all(root, Model(), monkeypatch)
    out = root / "outputs/scope" / IID
    from scope_analysis.stage1.schema import Retrieval
    spec = IssueSpec(**json.loads((out / "issue_spec.json").read_text()))
    retrieval = Retrieval(**json.loads((out / "retrieval.json").read_text()))
    return spec, retrieval


def test_grounding_rejects_unknown_ids_and_model_definite(tmp_path, monkeypatch):
    spec, retrieval = _spec_and_retrieval(tmp_path, monkeypatch)
    setter = next(c.stable_id for c in retrieval.candidates if c.role == "property_setter")
    items = [i.model_dump() for i in spec.requirements + spec.triggers]
    raw = {"items": [{"item_id": "REQ-1", "mappings": [
        {"stable_id": "pkg.nowhere|x|y|function|function|0", "role": "likely_implementation",
         "relationship": "implements", "confidence": "possible", "reason": "r"},
        {"stable_id": setter, "role": "likely_implementation", "relationship": "implements",
         "confidence": "definite", "reason": "r"},
        {"stable_id": setter, "role": "made_up_role", "relationship": "implements",
         "confidence": "weak", "reason": "r"},
        {"stable_id": setter, "role": "symptom_site", "relationship": "raises_symptom",
         "confidence": "weak", "reason": "r", "evidence_lines": [1, 500]}]},
        {"item_id": "REQ-99", "mappings": []}]}
    named = named_symbols(spec, retrieval)
    result, rejected, errors, notes = validate_grounding(raw, items, retrieval, named)
    joined = " ".join(errors)
    assert "is not a candidate; use a label" in joined
    assert "only code may assign 'definite'" in joined
    assert "made_up_role" in joined and "fall outside" in joined
    assert "unknown item_id 'REQ-99'" in joined
    trig = next(g for g in result["items"] if g.item_id == "TRIG-1")
    assert trig.unresolved_reason                                # never silently grounded
    # Final round: a model 'definite' is reduced to 'possible'.
    _, _, _, notes = validate_grounding(
        {"items": [{"item_id": "REQ-1", "mappings": [raw["items"][0]["mappings"][1]]}]},
        items, retrieval, [], final_round=True)
    assert "reduced to 'possible'" in notes


def test_alternatives_need_two_valid_options(tmp_path, monkeypatch):
    spec, retrieval = _spec_and_retrieval(tmp_path, monkeypatch)
    setter = next(c.stable_id for c in retrieval.candidates if c.role == "property_setter")
    items = [i.model_dump() for i in spec.requirements]
    raw = {"items": [], "alternatives": [{"item_id": "REQ-1", "options": [
        {"label": "only one", "stable_ids": [setter], "rationale": ""}]}]}
    result, rejected, errors, _ = validate_grounding(raw, items, retrieval, [])
    assert result["alternatives"] == []
    assert any("at least two" in e for e in errors)


# ---- confidence, definition roles and conditional changes ---------------------

def _mapping(stable_id, role, item="REQ-1", confidence="possible"):
    return {"stable_id": stable_id, "role": role, "relationship": "implements",
            "confidence": confidence, "reason": "r"}


def test_definite_only_for_symptom_sites_on_the_issue_traceback(tmp_path, monkeypatch):
    from scope_analysis.stage1.schema import RetrievalReason
    spec, retrieval = _spec_and_retrieval(tmp_path, monkeypatch)
    setter = next(c for c in retrieval.candidates if c.role == "property_setter")
    values = next(c for c in retrieval.candidates if c.qname.endswith("QuerySet.values"))
    values.reasons.append(RetrievalReason(signal="traceback_frame", detail="values", weight=4.0))
    items = [i.model_dump() for i in spec.requirements + spec.observed_failures]
    named = named_symbols(spec, retrieval)
    raw = {"items": [
        {"item_id": "REQ-1", "mappings": [_mapping(setter.stable_id, "likely_implementation"),
                                          _mapping(setter.stable_id, "protected", confidence="weak"),
                                          _mapping(values.stable_id, "allowed_supporting")]},
        {"item_id": "FAIL-1", "mappings": [_mapping(values.stable_id, "symptom_site", confidence="weak"),
                                           _mapping(setter.stable_id, "symptom_site", confidence="weak")]}]}
    result, _, errors, _ = validate_grounding(raw, items, retrieval, named)
    assert errors == []
    got = {(g.item_id, m.qname, m.role): m for g in result["items"] for m in g.mappings}
    # named, but not definite in any role
    assert got[("REQ-1", setter.qname, "likely_implementation")].confidence == "possible"
    assert got[("REQ-1", setter.qname, "protected")].confidence == "weak"
    assert got[("REQ-1", setter.qname, "protected")].named_in_issue
    # traceback frame + symptom site -> definite; same candidate in another role -> model's
    assert got[("FAIL-1", values.qname, "symptom_site")].confidence == "definite"
    assert got[("FAIL-1", values.qname, "symptom_site")].confidence_source == "issue_traceback"
    assert got[("REQ-1", values.qname, "allowed_supporting")].confidence == "possible"
    # no traceback through the setter -> stays weak even as a symptom site
    assert got[("FAIL-1", setter.qname, "symptom_site")].confidence == "weak"


def _scope_for(tmp_path, monkeypatch, answer):
    root = make_project(tmp_path / "proj")
    files = run_all(root, Model(grounding_answer=answer), monkeypatch)
    return json.loads(files["expected_scope.json"])


def test_conditional_change_links_trigger_and_preservation(tmp_path, monkeypatch):
    def answer(prompt):
        setter = label(prompt, "QuerySet.query", "property_setter")
        return {"items": [
            {"item_id": "REQ-1", "mappings": [_mapping(setter, "likely_implementation")]},
            {"item_id": "TRIG-1", "mappings": [_mapping(setter, "likely_implementation")]},
            {"item_id": "PRES-1", "mappings": [_mapping(setter, "protected", confidence="weak")]}]}
    scope = _scope_for(tmp_path, monkeypatch, answer)
    [cond] = scope["conditional_changes"]
    assert cond["definition_role"] == "property_setter"
    assert cond["change_allowed_for"] == ["REQ-1", "TRIG-1"]
    assert cond["trigger_items"] == ["TRIG-1"] and cond["trigger_clear"] is True
    assert cond["must_preserve"] == ["PRES-1"]
    assert "may change only for TRIG-1" in cond["note"]
    assert scope["coverage"]["conditional_changes"] == 1


def test_conditional_change_says_when_the_trigger_is_unclear(tmp_path, monkeypatch):
    def answer(prompt):
        setter = label(prompt, "QuerySet.query", "property_setter")
        getter = label(prompt, "QuerySet.query", "property_getter")
        return {"items": [
            {"item_id": "REQ-1", "mappings": [_mapping(setter, "likely_implementation"),
                                              _mapping(getter, "entry_point")]},
            {"item_id": "PRES-1", "mappings": [_mapping(setter, "protected", confidence="weak"),
                                               _mapping(getter, "protected", confidence="weak")]}]}
    scope = _scope_for(tmp_path, monkeypatch, answer)
    [cond] = scope["conditional_changes"]           # getter is entry point + protected: not one
    assert cond["trigger_clear"] is False and cond["trigger_items"] == []
    assert cond["note"].startswith("trigger unclear")
    roles = {e["definition_role"] for e in scope["protected_scope"]}
    assert roles == {"property_getter", "property_setter"}     # the two rows are distinguishable


def test_labels_full_ids_and_single_evidence_lines_are_accepted(tmp_path, monkeypatch):
    spec, retrieval = _spec_and_retrieval(tmp_path, monkeypatch)
    from scope_analysis.stage1.grounding import candidate_labels
    labels = candidate_labels(retrieval)
    by_id = {sid: lab for lab, sid in labels.items()}
    setter = next(c for c in retrieval.candidates if c.role == "property_setter")
    values = next(c for c in retrieval.candidates if c.qname.endswith("QuerySet.values"))
    items = [i.model_dump() for i in spec.requirements]
    first_line = setter.start_line
    raw = {"items": [{"item_id": "REQ-1", "mappings": [
        {"candidate": by_id[setter.stable_id], "role": "likely_implementation",
         "relationship": "implements", "confidence": "possible", "reason": "r",
         "evidence_lines": [first_line]},                              # one number
        {"stable_id": values.stable_id, "role": "allowed_supporting",   # full id still fine
         "relationship": "helper", "confidence": "weak", "reason": "r",
         "evidence_lines": first_line and [0, 0]},
        {"candidate": f"[{by_id[values.stable_id].lower()}]", "role": "entry_point",
         "relationship": "entry_point", "confidence": "weak", "reason": "r"}]}],
        "alternatives": [{"item_id": "REQ-1", "options": [
            {"label": "a", "candidates": [by_id[setter.stable_id]], "rationale": ""},
            {"label": "b", "candidates": [by_id[values.stable_id], "C999"], "rationale": ""}]}]}
    result, rejected, errors, _ = validate_grounding(raw, items, retrieval, [])
    req = result["items"][0]
    assert {(m.qname, m.role) for m in req.mappings} == {
        (setter.qname, "likely_implementation"), (values.qname, "allowed_supporting"),
        (values.qname, "entry_point")}
    impl = next(m for m in req.mappings if m.role == "likely_implementation")
    assert impl.evidence is not None and impl.evidence.start_line == impl.evidence.end_line
    # C999 is unknown: reported, but the alternative is kept with its valid options
    assert any("C999" in e for e in errors)
    [alt] = result["alternatives"]
    assert [o.stable_ids for o in alt.options] == [[setter.stable_id], [values.stable_id]]
    # a miscopied full id is still rejected, with a hint to use labels
    bad = setter.stable_id.replace(setter.qname, setter.qname + "X")
    _, _, errors, _ = validate_grounding({"items": [{"item_id": "REQ-1", "mappings": [
        {"stable_id": bad, "role": "likely_implementation", "relationship": "implements",
         "confidence": "possible", "reason": "r"}]}]}, items, retrieval, [])
    assert any("use a label" in e for e in errors)
