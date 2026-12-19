"""Stage 1B: issue-only specification, quote validation, repair, freezing."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from scope_analysis.stage1.issue_spec import extract_issue_spec, grounded, validate
from scope_analysis.stage1.llm import LLMSettings
from scope_analysis.stage1.pipeline import run_issue_spec
from scope_analysis.stage1.prompts import issue_spec_prompt
from scope_analysis.stage1.schema import IssueRecord

ISSUE_TEXT = (
    "xr.where with scalar as second argument fails with keep_attrs=True\n"
    "```python\nxr.where(xr.DataArray([1, 2, 3]) > 0, 1, 0)\n```\n"
    "fails with IndexError: list index out of range\n"
    "The workaround is to pass `keep_attrs=False`\n"
)
ISSUE = IssueRecord(instance_id="pydata__xarray-1", repo="pydata/xarray",
                    base_commit="abc1234", problem_statement=ISSUE_TEXT)


def good_answer(**overrides) -> dict:
    answer = {
        "summary": "xr.where fails when the second argument is a scalar and keep_attrs=True.",
        "observed_failures": [{"id": "FAIL-1", "statement": "IndexError is raised",
                               "evidence_quotes": ["IndexError: list index out of range"],
                               "explicitness": "explicit"}],
        "requirements": [{"id": "REQ-1", "statement": "where accepts a scalar x with keep_attrs=True",
                          "evidence_quotes": ["xr.where with scalar as second argument fails"],
                          "explicitness": "explicit"}],
        "triggers": [{"id": "TRIG-1", "statement": "x is a scalar and keep_attrs=True",
                      "evidence_quotes": ["scalar as second argument"], "explicitness": "explicit"}],
        "expected_outcomes": [],
        "preservation_requirements": [{"id": "PRES-1", "statement": "keep_attrs=False keeps working",
                                       "evidence_quotes": [], "explicitness": "inferred",
                                       "inference_basis": "the workaround already works"}],
        "exclusions": [], "examples": [],
        "named_components": [{"text": "xr.where", "kind": "function",
                              "evidence_quote": "xr.where with scalar"}],
        "ambiguities": [{"id": "AMB-1", "question": "Which attributes should a scalar x keep?",
                         "evidence_quotes": []}],
    }
    answer.update(overrides)
    return answer


@dataclass
class _Resp:
    text: str
    cached: bool = False
    seconds: float = 0.0


class FakeModel:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, prompt, **kwargs):
        self.prompts.append((prompt, kwargs))
        answer = self.answers.pop(0)
        return _Resp(answer if isinstance(answer, str) else json.dumps(answer))


def test_quote_grounding_is_verbatim_up_to_whitespace():
    assert grounded("scalar  as\nsecond argument", ISSUE_TEXT)
    assert grounded("“scalar as second argument”".strip("“”"), ISSUE_TEXT)
    assert not grounded("scalar as the second argument", ISSUE_TEXT)
    assert not grounded("scalar ... argument", ISSUE_TEXT)


def test_valid_answer_is_kept_with_provenance(tmp_path):
    model = FakeModel(good_answer())
    spec = extract_issue_spec(ISSUE, LLMSettings(cache_dir=tmp_path), transport=model)
    assert [r.id for r in spec.requirements] == ["REQ-1"]
    assert spec.preservation_requirements[0].explicitness == "inferred"
    assert spec.rejected == [] and not spec.provenance.repaired
    assert spec.provenance.quotes_rejected == 0
    assert len(model.prompts) == 1


def test_bad_quote_triggers_one_repair(tmp_path):
    bad = good_answer(requirements=[{"id": "REQ-1", "statement": "support scalars",
                                     "evidence_quotes": ["scalars must be supported"],
                                     "explicitness": "explicit"}])
    model = FakeModel(bad, good_answer())
    spec = extract_issue_spec(ISSUE, LLMSettings(cache_dir=tmp_path), transport=model)
    assert spec.provenance.repaired and spec.rejected == []
    repair_prompt_text = model.prompts[1][0]
    assert "scalars must be supported" in repair_prompt_text and "not verbatim" in repair_prompt_text
    assert model.prompts[1][1]["variant"] == "repair-1"


def test_items_still_invalid_after_repair_are_rejected_not_kept(tmp_path):
    still_bad = good_answer(triggers=[{"id": "TRIG-1", "statement": "invented",
                                       "evidence_quotes": ["never said this"],
                                       "explicitness": "explicit"}])
    model = FakeModel(still_bad, still_bad)
    spec = extract_issue_spec(ISSUE, LLMSettings(cache_dir=tmp_path), transport=model)
    assert spec.triggers == []
    assert spec.rejected[0].section == "triggers"
    assert "not verbatim" in spec.rejected[0].reasons[0]
    assert [r.id for r in spec.requirements] == ["REQ-1"]       # valid parts survive


def test_validation_rules():
    raw = good_answer(
        requirements=[
            {"id": "REQ-1", "statement": "x", "evidence_quotes": [], "explicitness": "explicit"},
            {"id": "REQ-2", "statement": "y", "evidence_quotes": [], "explicitness": "inferred"},
            {"id": "BAD-3", "statement": "z", "evidence_quotes": ["keep_attrs=True"],
             "explicitness": "explicit"},
        ],
        named_components=[{"text": "apply_ufunc", "kind": "function",
                           "evidence_quote": "keep_attrs=True"}],
    )
    kept, rejected, errors, _ = validate(raw, ISSUE_TEXT)
    reasons = {r.item.get("id", r.item.get("text")): r.reasons for r in rejected}
    assert "explicit item without a verbatim quote" in reasons["REQ-1"]
    assert "inferred item without an inference_basis" in reasons["REQ-2"]
    assert any("should look like REQ-1" in x for x in reasons["BAD-3"])
    assert any("does not appear" in x for x in reasons["apply_ufunc"])
    assert kept["requirements"] == []
    assert "no valid requirement or expected outcome" in errors


def test_prompt_contains_only_issue_material():
    prompt = issue_spec_prompt(ISSUE_TEXT, ["xr.where", "keep_attrs"])
    assert ISSUE_TEXT in prompt
    for leak in ("diff --git", "gold", "candidate", "test_patch", "FAIL_TO_PASS", "work/"):
        assert leak not in prompt
    assert prompt == issue_spec_prompt(ISSUE_TEXT, ["xr.where", "keep_attrs"])


def test_pipeline_freezes_and_reuses_the_spec(tmp_path):
    root = tmp_path / "proj"
    cache = root / "cache" / "scope"
    cache.mkdir(parents=True)
    (cache / "issues.jsonl").write_text(json.dumps(ISSUE.model_dump()) + "\n")
    settings = LLMSettings(cache_dir=Path("cache/scope/llm"))
    model = FakeModel(good_answer())
    first = run_issue_spec(ISSUE.instance_id, project_root=root, settings=settings,
                           transport=model)
    assert not first["reused"]
    frozen = (root / "outputs/scope" / ISSUE.instance_id / "issue_spec.json").read_text()
    second = run_issue_spec(ISSUE.instance_id, project_root=root,
                            settings=LLMSettings(cache_dir=Path("cache/scope/llm")),
                            transport=FakeModel())      # would fail if called
    assert second["reused"]
    assert (root / "outputs/scope" / ISSUE.instance_id / "issue_spec.json").read_text() == frozen
    meta = json.loads((root / "outputs/scope" / ISSUE.instance_id / "stage1_meta.json").read_text())
    assert meta["steps"]["issue_spec"]["inputs"] == ["problem_statement"]
    assert meta["steps"]["issue_spec"]["reused_frozen_spec"] is True
