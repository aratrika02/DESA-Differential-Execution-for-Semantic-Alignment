from copy import deepcopy
import json
from pathlib import Path

import pytest

from intent_comparison import cli
from intent_comparison.repair import (
    REPAIR_VERSION, apply_repairs, build_repair_prompt, input_hashes, quote_errors,
)
from intent_comparison.transport import Response


def example():
    issue = {"problem_statement": "The expected behavior is required.", "hints_text": ""}
    a = {"intent": "This implements expected behavior."}
    b = {"intent": "This preserves existing behavior."}
    result = {
        "arm_a": {"alignment": "aligned", "behavior_changes": [], "evidence": [{
            "issue_excerpt": "expected behavior", "intent_excerpt": "implements expected behavior",
            "explanation": "The behavior matches.",
        }]},
        "arm_b": {"alignment": "partially_aligned", "behavior_changes": [], "evidence": [{
            "issue_excerpt": "preserves existing behavior",  # wrong source
            "intent_excerpt": "preserves existing behavior", "explanation": "Preserves the baseline.",
        }]},
        "relative_verdict": "a_more_aligned", "confidence": "medium",
        "reason": "A addresses the requirement; B preserves the baseline.",
        "hints_effect": {"used": False, "changed_verdict": False, "hint_excerpt": "", "summary": "No hints."},
    }
    return issue, a, b, result


def patch_for(errors, replacement="expected behavior"):
    return {"replacements": [{"path": error["path"], "original": error["original"],
                              "replacement": replacement} for error in errors]}


def test_repairs_only_invalid_fields_and_preserves_original():
    issue, a, b, result = example()
    original = deepcopy(result)
    errors = quote_errors(result, issue, a, b, cli._is_grounded_excerpt)
    repaired, changes = apply_repairs(result, errors, patch_for(errors))
    cli._validate_anonymous(repaired)
    cli._validate_grounding(repaired, issue, a, b)
    assert result == original
    expected = deepcopy(original)
    expected["arm_b"]["evidence"][0]["issue_excerpt"] = "expected behavior"
    assert repaired == expected
    assert changes[0]["before"] == "preserves existing behavior"
    assert changes[0]["source"] == "problem_statement"


@pytest.mark.parametrize("kind", ["wrong_source", "invented", "null", "empty", "missing",
                                   "duplicate", "verdict", "valid_field", "wrong_original"])
def test_bad_repairs_are_rejected_without_mutating_judgment(kind):
    issue, a, b, result = example()
    original = deepcopy(result)
    errors = quote_errors(result, issue, a, b, cli._is_grounded_excerpt)
    patch = patch_for(errors)
    if kind in {"wrong_source", "invented", "null", "empty"}:
        patch["replacements"][0]["replacement"] = {
            "wrong_source": "preserves existing behavior", "invented": "not required",
            "null": None, "empty": " ",
        }[kind]
    elif kind == "missing":
        patch["replacements"] = []
    elif kind == "duplicate":
        patch["replacements"] *= 2
    elif kind == "verdict":
        patch["relative_verdict"] = "both_aligned"
    elif kind == "valid_field":
        patch["replacements"][0]["path"] = "arm_a.evidence[1].issue_excerpt"
    else:
        patch["replacements"][0]["original"] = "a different response"
    with pytest.raises(ValueError):
        apply_repairs(result, errors, patch)
    assert result == original


def setup_cli(monkeypatch, tmp_path):
    issue, a, b, original = example()
    monkeypatch.setattr(cli, "_build_for_instance", lambda *args: ("prompt", issue, a, b))
    key = tmp_path / "packs" / "case" / "key.json"
    key.parent.mkdir(parents=True)
    key.write_text(json.dumps({"A": "gold", "B": "candidate"}))
    return issue, a, b, original


def compare_args(tmp_path):
    return ["compare", "case", "--outputs", str(tmp_path)]


def test_compare_repair_end_to_end_with_no_network(monkeypatch, tmp_path):
    issue, a, b, original = setup_cli(monkeypatch, tmp_path)
    calls = []

    def fake_call(prompt, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return Response(json.dumps(original), False, 1.0)
        assert kwargs["prompt_version"] == REPAIR_VERSION
        assert '"source_name": "problem_statement"' in prompt
        errors = quote_errors(original, issue, a, b, cli._is_grounded_excerpt)
        return Response(json.dumps(patch_for(errors)), False, 1.0)

    monkeypatch.setattr(cli, "call_openrouter", fake_call)
    assert cli.main(compare_args(tmp_path)) == 0
    assert len(calls) == 2
    directory = tmp_path / "intent_comparison" / "case"
    record = json.loads(next(directory.glob("alignment_*.json")).read_text())
    assert record["quotation_repair"]["original_anonymous_judgment"] == original
    assert record["quotation_repair"]["method"] == "model_quote_repair"
    assert json.loads(next(directory.glob("invalid_*.json")).read_text()) == original
    assert record["anonymous_judgment"]["relative_verdict"] == original["relative_verdict"]


def test_valid_comparison_never_makes_repair_call(monkeypatch, tmp_path):
    issue, a, b, original = setup_cli(monkeypatch, tmp_path)
    original["arm_b"]["evidence"][0]["issue_excerpt"] = "expected behavior"
    calls = []

    def fake_call(*args, **kwargs):
        calls.append(kwargs)
        return Response(json.dumps(original), True, 0)

    monkeypatch.setattr(cli, "call_openrouter", fake_call)
    assert cli.main(compare_args(tmp_path)) == 0
    assert len(calls) == 1


@pytest.mark.parametrize("disable", [False, True])
def test_failed_repair_returns_failure_and_does_not_show_stale_alignment(monkeypatch, tmp_path, disable):
    issue, a, b, original = setup_cli(monkeypatch, tmp_path)
    calls = []
    directory = tmp_path / "intent_comparison" / "case"
    directory.mkdir(parents=True)
    stale = directory / "alignment_z-ai_glm-5.3_high_problem_only.json"
    stale.write_text('{"old": true}')

    def fake_call(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return Response(json.dumps(original), True, 0)
        errors = quote_errors(original, issue, a, b, cli._is_grounded_excerpt)
        return Response(json.dumps(patch_for(errors, None)), False, 1)

    monkeypatch.setattr(cli, "call_openrouter", fake_call)
    args = compare_args(tmp_path) + (["--no-quote-repair"] if disable else [])
    assert cli.main(args) == 1
    assert len(calls) == (1 if disable else 2)
    assert not stale.exists()
    assert len(list((directory / "superseded").glob("*.json"))) == 1


def test_validate_saved_checks_review_hash_and_never_calls_provider(monkeypatch, tmp_path):
    issue, a, b, original = setup_cli(monkeypatch, tmp_path)
    def no_network(*args, **kwargs):
        pytest.fail("validate-saved must never call a provider")
    monkeypatch.setattr(cli, "call_openrouter", no_network)
    raw = tmp_path / "original.json"
    raw.write_text(json.dumps(original))
    errors = quote_errors(original, issue, a, b, cli._is_grounded_excerpt)
    review = {"response_sha256": cli._digest(raw.read_text()), "inputs": input_hashes(issue, a, b),
              "prompt_version": "issue-intent-alignment-v3", **patch_for(errors)}
    repairs = tmp_path / "review.json"
    repairs.write_text(json.dumps(review))
    args = ["validate-saved", "case", str(raw), "--outputs", str(tmp_path),
            "--repairs", str(repairs), "--source-prompt-version", "issue-intent-alignment-v3"]
    assert cli.main(args) == 0
    record = json.loads(next((tmp_path / "intent_comparison" / "case").glob("alignment_*.json")).read_text())
    assert record["prompt_version"] == "issue-intent-alignment-v3"
    assert record["quotation_repair"]["method"] == "reviewed_quote_repair"
    assert raw.read_text() == json.dumps(original)
    review["response_sha256"] = "changed-response"
    repairs.write_text(json.dumps(review))
    assert cli.main(args) == 1


def test_empty_normalised_quote_is_not_grounded():
    assert not cli._is_grounded_excerpt("`\u200b`", "some text")


def test_repair_prompt_has_no_other_sources_or_roles():
    issue, a, b, result = example()
    errors = quote_errors(result, issue, a, b, cli._is_grounded_excerpt)
    prompt = build_repair_prompt(errors)
    assert a["intent"] not in prompt
    assert b["intent"] not in prompt
    assert issue["problem_statement"] in prompt
    assert "gold" not in prompt
    assert "candidate" not in prompt


def test_table_reports_missing_results_even_when_other_instances_succeeded(monkeypatch, tmp_path, capsys):
    issue, a, b, original = setup_cli(monkeypatch, tmp_path)
    original["arm_b"]["evidence"][0]["issue_excerpt"] = "expected behavior"
    monkeypatch.setattr(cli, "call_openrouter", lambda *args, **kwargs: Response(json.dumps(original), True, 0))
    assert cli.main(compare_args(tmp_path)) == 0
    assert cli.main(["table", "case", "missing", "--outputs", str(tmp_path)]) == 1
    assert "missing validated comparisons: missing" in capsys.readouterr().err
