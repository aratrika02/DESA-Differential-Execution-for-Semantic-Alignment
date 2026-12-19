from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from intent_comparison.cli import (
    _is_grounded_excerpt,
    _normalise_anonymous_schema,
    _retire_existing_alignment,
    _validate_anonymous,
    _validate_grounding,
    translate_result,
)
from intent_comparison.issues import read_issue_rows, sanitise_issue_row, write_issue_rows
from intent_comparison.prompt import PROMPT_VERSION, build_prompt


def _judgment(verdict="a_more_aligned"):
    evidence = [{
        "issue_excerpt": "expected behavior",
        "intent_excerpt": "implements expected behavior",
        "explanation": "the behaviors match",
    }]
    return {
        "arm_a": {"alignment": "aligned", "evidence": evidence},
        "arm_b": {"alignment": "partially_aligned", "evidence": evidence},
        "relative_verdict": verdict,
        "reason": "A covers the material requirement.",
        "hints_effect": {
            "used": True,
            "changed_verdict": False,
            "hint_excerpt": "supporting hint",
            "summary": "Corroborates.",
        },
        "confidence": "high",
    }


def test_issue_cache_drops_answer_fields(tmp_path):
    raw = {
        "instance_id": "repo__issue-1",
        "problem_statement": "problem",
        "hints_text": "hint",
        "patch": "secret gold patch",
        "test_patch": "secret tests",
        "FAIL_TO_PASS": ["secret"],
    }
    clean = sanitise_issue_row(raw)
    assert set(clean) == {"instance_id", "problem_statement", "hints_text"}
    path = tmp_path / "issues.jsonl"
    write_issue_rows(path, [raw])
    assert read_issue_rows(path) == {"repo__issue-1": clean}
    assert "secret" not in path.read_text(encoding="utf-8")


def test_prompt_uses_anonymous_arms_and_labels_hints_as_supplementary():
    prompt = build_prompt("primary requirement", "secondary clue", "intent one", "intent two")
    assert '"anonymous_intent_a"' in prompt
    assert '"anonymous_intent_b"' in prompt
    assert '"hints_text"' in prompt
    assert "primary requirement" in prompt
    assert "secondary clue" in prompt
    assert "gold intent" not in prompt.lower()
    assert "candidate intent" not in prompt.lower()
    assert "absent/default/OFF" in prompt
    assert "preserved default/OFF state" in prompt
    assert "final line in a traceback" in prompt
    assert "root-cause fix" in prompt
    assert PROMPT_VERSION == "issue-intent-alignment-v7"
    assert "issue_excerpt must come ONLY from problem_statement" in prompt


def test_translation_reveals_roles_after_anonymous_verdict():
    anonymous = _judgment("a_more_aligned")
    _validate_anonymous(anonymous)
    translated = translate_result(anonymous, {"A": "candidate", "B": "gold"})
    assert translated["verdict"] == "candidate_more_aligned"
    assert translated["candidate"]["anonymous_arm"] == "A"
    assert translated["gold"]["anonymous_arm"] == "B"


def test_grounding_requires_exact_excerpts():
    anonymous = _judgment()
    issue = {"problem_statement": "The expected behavior is required.", "hints_text": "A supporting hint."}
    a = {"intent": "This implements expected behavior."}
    b = {"intent": "This implements expected behavior too."}
    _validate_grounding(anonymous, issue, a, b)

    anonymous["arm_a"]["evidence"][0]["issue_excerpt"] = "words not present"
    with pytest.raises(ValueError, match="grounded in the problem statement"):
        _validate_grounding(anonymous, issue, a, b)


def test_grounding_allows_omitted_evidence_ids_and_ordered_ellipsis():
    source = (
        "lazy wrappers called `SimpleLazyObject`, DOC-481d875661 are handled; "
        "then the value is treated as a model instance and replaced by `value.pk`"
    )
    assert _is_grounded_excerpt(
        "lazy wrappers called `SimpleLazyObject` are handled",
        source,
    )
    assert _is_grounded_excerpt(
        "lazy wrappers ... replaced by `value.pk`",
        source,
    )
    assert not _is_grounded_excerpt("lazy wrappers become database rows", source)


def test_grounding_normalizes_numbered_multiline_traceback_comments():
    source = (
        "   1810     # keep the attributes of x, the second parameter, by default to\n"
        "   1811     # be consistent with the `where` method of `DataArray` and `Dataset`"
    )
    excerpt = (
        "# keep the attributes of x, the second parameter, by default to be consistent "
        "with the `where` method of `DataArray` and `Dataset`"
    )
    assert _is_grounded_excerpt(excerpt, source)


def test_grounding_allows_case_only_difference_across_ellipsis():
    source = (
        "A new module-level function `merge_members_option(options)` is added. "
        "Its docstring says it merges the members option."
    )
    excerpt = (
        "a new module-level function `merge_members_option(options)` ... "
        "merges the members option"
    )
    assert _is_grounded_excerpt(excerpt, source)


def test_grounding_ignores_markdown_code_ticks():
    source = (
        "Correspondingly, `modelform_factory` now only injects "
        "`formfield_callback` when `formfield_callback is not None`."
    )
    excerpt = (
        "modelform_factory now only injects formfield_callback when "
        "formfield_callback is not None"
    )
    assert _is_grounded_excerpt(excerpt, source)


def test_grounding_ignores_zero_width_formatting_characters():
    source = "modify \u200b`get_resolver` before the memoized function call"
    excerpt = "modify `get_resolver` before the memoized function call"
    assert _is_grounded_excerpt(excerpt, source)


def test_grounding_ignores_long_hash_typo_but_not_surrounding_words():
    source = (
        "Prior to 35431298226165986ad07e91f9d3aca721ff38ec it was possible "
        "to use a SimpleLazyObject in a queryset"
    )
    excerpt = (
        "Prior to 35431298226265986ad07e91f9d3aca721ff38ec it was possible "
        "to use a SimpleLazyObject in a queryset"
    )
    assert _is_grounded_excerpt(excerpt, source)
    assert not _is_grounded_excerpt(
        "Prior to 35431298226265986ad07e91f9d3aca721ff38ec it was impossible "
        "to use a SimpleLazyObject in a queryset",
        source,
    )


def test_b_more_aligned_translates_to_gold_when_b_is_gold():
    translated = translate_result(_judgment("b_more_aligned"), {"A": "candidate", "B": "gold"})
    assert translated["verdict"] == "gold_more_aligned"


def test_saved_shape_is_json_serializable():
    value = translate_result(_judgment("both_aligned"), {"A": "gold", "B": "candidate"})
    assert json.loads(json.dumps(value))["verdict"] == "both_aligned"


def test_unambiguous_explanation_key_typo_is_normalised():
    anonymous = _judgment()
    evidence = anonymous["arm_b"]["evidence"][0]
    evidence["planation"] = evidence.pop("explanation")

    assert _normalise_anonymous_schema(anonymous) is anonymous
    _validate_anonymous(anonymous)
    assert evidence["explanation"] == "the behaviors match"
    assert "planation" not in evidence


def test_forced_rerun_retires_existing_alignment(tmp_path):
    args = SimpleNamespace(
        outputs=tmp_path,
        model="vendor/model",
        reasoning="high",
        include_hints=False,
        repeat=1,
    )
    active = (
        tmp_path / "intent_comparison" / "case" /
        "alignment_vendor_model_high_problem_only.json"
    )
    active.parent.mkdir(parents=True)
    active.write_text('{"old": true}', encoding="utf-8")

    retired = _retire_existing_alignment(args, "case")

    assert retired is not None
    assert not active.exists()
    assert retired.parent.name == "superseded"
    assert json.loads(retired.read_text(encoding="utf-8")) == {"old": True}


def test_prompt_contains_symmetric_failure_and_causal_chain_rules():
    prompt = build_prompt("issue", "", "intent a", "intent b")
    assert "is a FAILURE of the behavior" in prompt
    assert "VERIFICATION GAP" in prompt
    assert "Judge both arms by the same standard" in prompt
    assert "including every traceback frame" in prompt
    assert "if they cannot settle it, rate that arm uncertain" in prompt
    assert "including when\n  both are partially_aligned" in prompt
    assert "Behavior changes beyond the request." not in prompt


def _change(needed, changes, excerpt="implements expected behavior"):
    return {"change": "x", "intent_excerpt": excerpt,
            "needed_for_reported_case": needed, "changes_previous_behavior": changes}


def test_classify_change_applies_rule_mechanically():
    from intent_comparison.cli import classify_change
    assert classify_change(_change(False, "yes")) == "failure"
    assert classify_change(_change(False, "unknown")) == "verification_gap"
    assert classify_change(_change(False, "no")) == "not_counted"
    assert classify_change(_change(True, "yes")) == "not_counted"


def test_behavior_change_audit_flags_inconsistent_ratings():
    from intent_comparison.cli import behavior_change_audit
    result = _judgment("both_aligned")
    result["arm_a"]["behavior_changes"] = [_change(False, "yes")]
    result["arm_b"]["behavior_changes"] = []
    _validate_anonymous(result)
    audit = behavior_change_audit(result, {"a": "implements expected behavior", "b": ""})
    assert audit["arms"]["a"]["failures"] == 1 and audit["arms"]["b"]["failures"] == 0
    assert any("rated aligned despite" in f for f in audit["flags"])
    assert any("both_aligned although only arm_a" in f for f in audit["flags"])

    result["relative_verdict"] = "a_more_aligned"
    audit = behavior_change_audit(result, {"a": "implements expected behavior", "b": ""})
    assert any("favours arm_a, the only arm with counted failures" in f for f in audit["flags"])


def test_invalid_behavior_change_item_is_rejected():
    import pytest
    result = _judgment()
    result["arm_a"]["behavior_changes"] = [{"change": "x", "needed_for_reported_case": "no"}]
    with pytest.raises(ValueError, match="behavior_changes"):
        _validate_anonymous(result)
