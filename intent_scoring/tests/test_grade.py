import json
from pathlib import Path

import pytest

from intent_scoring import cli
from intent_scoring.grade import build_grade, check_grade, validate_grade
from intent_scoring.grade_prompt import build_grade_prompt
from intent_scoring.spec import Reply, WEIGHTS, expects

ISSUE = "Option --x should accept a list. Today --x takes no value."
INTENT = ("The patch makes --x accept a comma separated list (DEF-0123456789). "
          "When --x is absent nothing changes. It also rewrites the parser helper.")


def spec_item(id_, **extra):
    kind = id_.split("-")[0]
    item = {"id": id_, "type": kind, "statement": f"statement {id_}", "issue_quote": "q",
            "basis": "explicit", **extra}
    item["weight"] = WEIGHTS[kind]
    item["expects"] = expects(item)
    return item


SPEC = {"items": [spec_item("RULE-1"), spec_item("STATE-1", state_kind="existing"),
                  spec_item("FIX-1"), spec_item("AMB-1", options=["a", "b", "c"])],
        "spec_sha256": "s" * 64, "prompt_version": "intent-spec-v6"}


def graded(id_, basis="stated", score=1.0, quote="accept a comma separated list", **extra):
    return {"id": id_, "basis": basis, "cases_satisfied": ["main"], "cases_not_satisfied": [],
            "problems": [], "intent_quote": quote, "evidence_ids": [], "score": score,
            "reason": "because", **extra}


def answer(**overrides):
    items = {"RULE-1": graded("RULE-1"),
             "STATE-1": graded("STATE-1", quote="When --x is absent nothing changes"),
             "FIX-1": graded("FIX-1")}
    items.update(overrides)
    return {"items": list(items.values()),
            "ambiguities": [{"id": "AMB-1", "choice": "2", "intent_quote": ""}],
            "overall": {"score": 0.9, "reason": "ok"}}


class Script:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, prompt, *, system, variant, prompt_version=None):
        self.calls.append({"prompt": prompt, "variant": variant, "version": prompt_version})
        r = self.replies.pop(0)
        return Reply(r if isinstance(r, str) else json.dumps(r), False, 0.0)


def run(*replies, variant=None):
    model = Script(*replies)
    return build_grade("x", "A", ISSUE, SPEC, INTENT, model, variant=variant), model


# --- prompt -----------------------------------------------------------------

def test_prompt_shows_one_intent_and_labels_but_no_weights():
    prompt = build_grade_prompt(ISSUE, SPEC["items"], INTENT)
    payload = json.loads(prompt.split("INPUT JSON", 1)[1])
    assert payload["patch_intent"] == INTENT and payload["problem_statement"] == ISSUE
    shown = {i["id"]: i for i in payload["checklist"]}
    assert shown["STATE-1"]["expects"] == "keep" and shown["RULE-1"]["expects"] == "change"
    assert shown["AMB-1"]["options"] == {"1": "a", "2": "b", "3": "c"}
    assert all("weight" not in i and "issue_quote" not in i for i in payload["checklist"])
    assert "gold" not in prompt.lower() and "candidate" not in prompt.lower()


# --- structure ----------------------------------------------------------------

def test_clean_answer():
    record, model = run(answer())
    assert record["status"] == "ok" and len(model.calls) == 1
    assert record["flags"] == [] and not record["low_coverage"]
    assert [i["id"] for i in record["items"]] == ["RULE-1", "STATE-1", "FIX-1"]
    assert record["ambiguities"][0]["choice"] == "2"
    assert record["inputs"]["intent_sha256"] and record["inputs"]["spec_sha256"] == "s" * 64


@pytest.mark.parametrize("mutate, expected", [
    (lambda a: a["items"].pop(), "graded 0 times"),
    (lambda a: a["items"].append(graded("RULE-1")), "graded 2 times"),
    (lambda a: a["items"][0].update(score=1.4), "score must be a number"),
    (lambda a: a["items"][0].update(score=True), "score must be a number"),
    (lambda a: a["items"][0].update(basis="guess"), "basis"),
    (lambda a: a["items"][0].update(problems=[{"kind": "bug", "text": "x"}]), "problems"),
    (lambda a: a["ambiguities"].clear(), "AMB-1 must appear exactly once"),
    (lambda a: a.pop("overall"), "'overall'"),
])
def test_structural_errors(mutate, expected):
    bad = answer()
    mutate(bad)
    assert any(expected in e for e in validate_grade(bad, SPEC["items"]))


def test_structural_repair_round():
    bad = answer()
    bad["items"].pop()
    record, model = run(bad, answer())
    assert record["status"] == "ok" and len(model.calls) == 2
    assert model.calls[1]["variant"] == "repair-1"
    assert "FIX-1 is graded 0 times" in model.calls[1]["prompt"]


def test_still_broken_after_repair_is_invalid():
    record, _ = run("not json", "still not json")
    assert record["status"] == "invalid" and record["errors"]


# --- silence rules (checks 6, 6b) ------------------------------------------------

def test_silence_scores_are_fixed_by_item_type():
    record, _ = run(answer(**{
            "FIX-1": graded("FIX-1", basis="not_mentioned", score=0.4, quote=""),
            "STATE-1": graded("STATE-1", basis="untouched", score=0.7, quote=""),
            "RULE-1": graded("RULE-1", basis="untouched", score=1.0, quote="")}))
    items = {i["id"]: i for i in record["items"]}
    assert items["FIX-1"]["score"] == 0.0 and "forced_score" in items["FIX-1"]["flags"]
    assert items["STATE-1"]["score"] == 1.0 and "forced_score" in items["STATE-1"]["flags"]
    # untouched on a change item becomes not_mentioned, 0.0
    assert items["RULE-1"]["basis"] == "not_mentioned" and items["RULE-1"]["score"] == 0.0
    assert {"basis_swapped", "forced_score"} <= set(items["RULE-1"]["flags"])
    assert items["RULE-1"]["model_score"] == 1.0          # the model's answer is kept
    assert record["low_coverage"]                          # 2 of 2 change items silent


def test_not_mentioned_on_keep_item_becomes_untouched():
    record, _ = run(answer(**{"STATE-1": graded("STATE-1", basis="not_mentioned",
                                                score=0.0, quote="")}))
    item = record["items"][1]
    assert item["basis"] == "untouched" and item["score"] == 1.0
    assert "basis_swapped" in item["flags"]


# --- quotes and evidence (checks 1, 2) -------------------------------------------

def test_bad_quote_is_repaired_with_a_grounded_excerpt():
    first = answer(**{"RULE-1": graded("RULE-1", quote="accepts lists of things")})
    fix = {"replacements": [{"path": "items.RULE-1",
                             "replacement": "accept a comma separated list"}]}
    record, model = run(first, fix)
    assert model.calls[1]["version"] == "intent-grade-quotes-v1"
    assert record["quote_repair"]["changes"][0]["after"] == "accept a comma separated list"
    assert record["items"][0]["flags"] == []


def test_ungrounded_repair_is_rejected_and_flagged():
    first = answer(**{"RULE-1": graded("RULE-1", quote="accepts lists of things")})
    fix = {"replacements": [{"path": "items.RULE-1", "replacement": "made up text"}]}
    record, _ = run(first, fix)
    assert record["quote_repair"]["changes"] == []
    assert "quote_unverified" in record["items"][0]["flags"]
    assert record["items"][0]["score"] == 1.0              # score kept, only flagged


def test_unknown_evidence_ids_are_flagged():
    record, _ = run(answer(**{"RULE-1": graded("RULE-1", evidence_ids=["DEF-0123456789",
                                                                       "CL-ffffffffff"])}))
    item = record["items"][0]
    assert "unknown_evidence_id" in item["flags"]
    assert item["unknown_evidence_ids"] == ["CL-ffffffffff"]


# --- consistency (checks 3-5) and AMB (check 7) -------------------------------------

@pytest.mark.parametrize("fields, flag", [
    ({"cases_satisfied": [], "cases_not_satisfied": ["x"], "score": 0.6},
     "score_high_for_cases"),
    ({"cases_not_satisfied": ["edge"], "score": 1.0}, "score_full_despite_problems"),
    ({"problems": [{"kind": "failure", "text": "x"}], "score": 1.0},
     "score_full_despite_problems"),
])
def test_consistency_flags(fields, flag):
    record, _ = run(answer(**{"RULE-1": graded("RULE-1", **fields)}))
    assert flag in record["items"][0]["flags"]
    assert record["items"][0]["score"] == fields["score"]


def test_a_gap_alone_does_not_lower_a_stated_score():
    record, _ = run(answer(**{"RULE-1": graded(
        "RULE-1", problems=[{"kind": "gap", "text": "not shown"}], score=0.85)}))
    item = record["items"][0]
    assert item["score"] == 1.0 and item["model_score"] == 0.85
    assert item["flags"] == ["gap_not_lowered"]


def test_a_listed_missing_case_or_failure_may_lower_the_score():
    record, _ = run(answer(**{
        "RULE-1": graded("RULE-1", cases_not_satisfied=["edge"], score=0.75),
        "FIX-1": graded("FIX-1", problems=[{"kind": "failure", "text": "x"}], score=0.5)}))
    items = {i["id"]: i for i in record["items"]}
    assert items["RULE-1"]["score"] == 0.75 and items["FIX-1"]["score"] == 0.5
    assert items["RULE-1"]["flags"] == [] and items["FIX-1"]["flags"] == []


def test_unverified_scores_are_kept_but_flagged():
    record, _ = run(answer(**{"STATE-1": graded("STATE-1", basis="unverified", score=0.5,
                                                quote="When --x is absent nothing changes")}))
    item = record["items"][1]
    assert item["score"] == 0.5 and item["flags"] == ["unverified_lowered"]


def test_amb_also_listed_under_items_is_dropped_without_a_repair_call():
    a = answer()
    a["items"].append({"id": "AMB-1", "choice": "2"})
    record, model = run(a)
    assert len(model.calls) == 1 and record["status"] == "ok"
    assert record["normalised"] == ["dropped duplicate AMB-1 from items (already under ambiguities)"]


@pytest.mark.parametrize("choice, final, flagged", [
    (2, "2", False), ("3", "3", False), ("unclear", "unclear", False),
    ("7", "unclear", True), ("b", "unclear", True), (True, "unclear", True),
])
def test_amb_choices(choice, final, flagged):
    a = answer()
    a["ambiguities"][0]["choice"] = choice
    record, _ = run(a)
    amb = record["ambiguities"][0]
    assert amb["choice"] == final and ("invalid_choice" in amb["flags"]) == flagged


# --- CLI ------------------------------------------------------------------------

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    issues = tmp_path / "issues.jsonl"
    issues.write_text(json.dumps({"instance_id": "x", "problem_statement": ISSUE,
                                  "hints_text": "HINT"}) + "\n")
    out = tmp_path / "out" / "intent_scoring" / "x"
    out.mkdir(parents=True)
    (out / "intent_spec.json").write_text(json.dumps({**SPEC, "status": "ok"}))
    packs = tmp_path / "packs" / "x"
    packs.mkdir(parents=True)
    for arm in "AB":
        (packs / f"intent_{arm.lower()}_z-ai_glm-5.3_high.json").write_text(json.dumps(
            {"instance_id": "x", "anonymous_patch": arm, "intent": INTENT}))
    (packs / "key.json").write_text(json.dumps({"A": "gold", "B": "candidate"}))

    real_read = Path.read_text
    def guarded(self, *a, **k):
        assert self.name != "key.json", "grading must never read key.json"
        return real_read(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", guarded)

    seen = []
    def fake_call(prompt, *, system, variant, prompt_version, **kwargs):
        seen.append({"prompt": prompt, "version": prompt_version, **kwargs})
        from intent_comparison.transport import Response
        return Response(json.dumps(answer()), False, 1.0)
    monkeypatch.setattr(cli, "call_openrouter", fake_call)
    args = ["--outputs", str(tmp_path / "out"), "--issues", str(issues),
            "--packs", str(tmp_path / "packs"), "--cache", str(tmp_path / "cache")]
    return out, args, seen


def test_cli_grades_both_arms_separately_without_key(workspace):
    out, args, seen = workspace
    assert cli.main(["grade", "x", *args]) == 0
    assert len(seen) == 2 and all(s["version"] == "intent-grade-v3" for s in seen)
    assert all(INTENT in s["prompt"] and "HINT" not in s["prompt"] for s in seen)
    for arm in "AB":
        record = json.loads((out / f"grade_{arm}.json").read_text())
        assert record["anonymous_arm"] == arm and record["status"] == "ok"
        assert "gold" not in json.dumps(record) and "candidate" not in json.dumps(record)
    assert cli.main(["show-grade", "x", "--outputs", args[1]]) == 0


def test_null_list_fields_are_read_as_empty_without_a_repair_call():
    a = answer()
    a["items"][0]["cases_not_satisfied"] = None
    del a["items"][0]["evidence_ids"]
    record, model = run(a)
    assert len(model.calls) == 1 and record["status"] == "ok"
    assert record["normalised"] == ["RULE-1: cases_not_satisfied, evidence_ids null or missing, read as []"]
