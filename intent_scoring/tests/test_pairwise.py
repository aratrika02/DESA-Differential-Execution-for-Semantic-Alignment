import csv
import json
from pathlib import Path

import pytest

from intent_scoring import cli
from intent_scoring.pairwise import build_pair, compute_pair, validate_pair
from intent_scoring.pairwise_prompt import MAX_NEW, build_pair_prompt
from intent_scoring.spec import Reply, WEIGHTS, expects

ISSUE = "Option --x should accept a list."
INTENT_A = "Patch A makes --x accept a list. It also removes the guard for empty input."
INTENT_B = "Patch B makes --x accept a list and leaves the empty-input guard in place."


def spec_item(id_, **extra):
    kind = id_.split("-")[0]
    item = {"id": id_, "type": kind, "statement": f"statement {id_}", "issue_quote": "q",
            "basis": "explicit", **extra}
    item["weight"] = WEIGHTS[kind]
    item["expects"] = expects(item)
    return item


SPEC = {"items": [spec_item("RULE-1"), spec_item("PRES-1"), spec_item("AMB-1", options=["a", "b"])],
        "spec_sha256": "s", "prompt_version": "intent-spec-v6"}


def arm(score=1.0, basis="stated", quote="accept a list", **extra):
    return {"basis": basis, "cases_satisfied": ["main"], "cases_not_satisfied": [],
            "problems": [], "intent_quote": quote, "evidence_ids": [], "score": score,
            "reason": "because", **extra}


def answer(new=True, new_quote="removes the guard for empty input", **override):
    behaviors = [
        {"id": "RULE-1", "source": "checklist", "A": arm(), "B": arm()},
        {"id": "PRES-1", "source": "checklist", "A": arm(basis="untouched", quote=""),
         "B": arm(basis="untouched", quote="")},
    ]
    if new:
        behaviors.append({"id": "NEW-1", "source": "intent_a",
                          "statement": "empty input is rejected", "evidence_quote": new_quote,
                          "A": arm(0.25, quote="removes the guard for empty input",
                                   cases_not_satisfied=["empty input"],
                                   problems=[{"kind": "failure", "text": "guard removed"}]),
                          "B": arm(basis="untouched", quote="")})
    for b in behaviors:
        b.update(override.get(b["id"], {}))
    return {"behaviors": behaviors,
            "ambiguities": [{"id": "AMB-1", "choice_a": "1", "choice_b": "2",
                             "quote_a": "", "quote_b": ""}],
            "overall": {"A": {"score": 0.7, "reason": ""}, "B": {"score": 0.9, "reason": ""}}}


class Script:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, prompt, *, system, variant, prompt_version=None):
        self.calls.append({"prompt": prompt, "variant": variant, "version": prompt_version})
        r = self.replies.pop(0)
        return Reply(r if isinstance(r, str) else json.dumps(r), False, 0.0)


def run(*replies):
    model = Script(*replies)
    return build_pair("x", ISSUE, SPEC, {"A": INTENT_A, "B": INTENT_B}, model), model


def test_prompt_shows_both_intents_and_no_weights():
    prompt = build_pair_prompt(ISSUE, SPEC["items"], INTENT_A, INTENT_B)
    payload = json.loads(prompt.split("INPUT JSON", 1)[1])
    assert payload["intent_a"] == INTENT_A and payload["intent_b"] == INTENT_B
    assert all("weight" not in i for i in payload["checklist"])
    assert "gold" not in prompt.lower() and "candidate" not in prompt.lower()


def test_clean_pair_with_a_new_behavior():
    record, model = run(answer())
    assert record["status"] == "ok" and len(model.calls) == 1
    assert [n["id"] for n in record["new_behaviors"]] == ["NEW-1"]
    a = {i["id"]: i for i in record["arms"]["A"]["items"]}
    b = {i["id"]: i for i in record["arms"]["B"]["items"]}
    assert a["NEW-1"]["score"] == 0.25 and a["NEW-1"]["expects"] == "keep"
    assert b["NEW-1"]["basis"] == "untouched" and b["NEW-1"]["score"] == 1.0


def test_new_behavior_without_grounded_evidence_is_dropped():
    bad = answer(new_quote="the patch breaks everything")
    record, model = run(bad, {"replacements": [{"path": "NEW-1.evidence_quote",
                                                "replacement": None}]})
    assert model.calls[1]["version"] == "intent-pair-quotes-v1"
    assert record["new_behaviors"] == [] and record["dropped_new"][0]["id"] == "NEW-1"
    assert "NEW-1" not in {i["id"] for i in record["arms"]["A"]["items"]}


def test_new_behavior_evidence_can_be_repaired():
    bad = answer(new_quote="removes the empty guard")
    record, _ = run(bad, {"replacements": [{"path": "NEW-1.evidence_quote",
                                            "replacement": "removes the guard for empty input"}]})
    assert [n["id"] for n in record["new_behaviors"]] == ["NEW-1"]


def test_missing_checklist_item_triggers_one_repair():
    bad = answer()
    bad["behaviors"].pop(0)
    record, model = run(bad, answer())
    assert record["status"] == "ok" and len(model.calls) == 2
    assert "RULE-1 is graded 0 times" in model.calls[1]["prompt"]


def test_too_many_new_behaviors_is_an_error():
    a = answer()
    for n in range(2, MAX_NEW + 2):
        extra = dict(a["behaviors"][2], id=f"NEW-{n}")
        a["behaviors"].append(extra)
    assert any("maximum" in e for e in validate_pair(a, SPEC["items"]))


def test_silence_rules_apply_per_arm_to_new_behaviors():
    a = answer(**{"NEW-1": {"B": arm(0.0, basis="not_mentioned", quote="")}})
    record, _ = run(a)
    b_new = {i["id"]: i for i in record["arms"]["B"]["items"]}["NEW-1"]
    assert b_new["basis"] == "untouched" and b_new["score"] == 1.0
    assert "basis_swapped" in b_new["flags"]


def test_compute_pair_by_hand():
    record, _ = run(answer())
    r = compute_pair(record, SPEC, {"A": "candidate", "B": "gold"})
    # RULE-1 w2 diff 0, PRES-1 w1 diff 0, NEW-1 w1 |1.0 - 0.25| = 0.75 ; total weight 4
    assert r["pair_disagreement"] == pytest.approx(0.75 / 4)
    assert r["pair_max_diff"] == pytest.approx(0.75)
    assert r["pair_gold_score"] == pytest.approx(1.0)
    assert r["pair_cand_score"] == pytest.approx((2 + 1 + 0.25) / 4)
    assert r["pair_signed_gap"] > 0
    assert r["amb_differ"] == 1 and r["new_behaviors"] == 1      # AMB reported, not in main
    assert r["roles"] == {"gold": "B", "candidate": "A"}


def test_cli_pair_score_and_table(tmp_path, monkeypatch):
    out = tmp_path / "out" / "intent_scoring" / "x"
    out.mkdir(parents=True)
    (out / "intent_spec.json").write_text(json.dumps({**SPEC, "status": "ok"}))
    issues = tmp_path / "issues.jsonl"
    issues.write_text(json.dumps({"instance_id": "x", "problem_statement": ISSUE,
                                  "hints_text": ""}) + "\n")
    packs = tmp_path / "packs" / "x"
    packs.mkdir(parents=True)
    for a, text in (("A", INTENT_A), ("B", INTENT_B)):
        (packs / f"intent_{a.lower()}_z-ai_glm-5.3_high.json").write_text(
            json.dumps({"instance_id": "x", "anonymous_patch": a, "intent": text}))
    (packs / "key.json").write_text(json.dumps({"A": "candidate", "B": "gold"}))

    real_read = Path.read_text
    reading_key_allowed = {"on": False}
    def guarded(self, *a, **k):
        if self.name == "key.json":
            assert reading_key_allowed["on"], "pair must never read key.json"
        return real_read(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", guarded)
    def fake_call(prompt, *, system, variant, prompt_version, **kw):
        from intent_comparison.transport import Response
        return Response(json.dumps(answer()), False, 1.0)
    monkeypatch.setattr(cli, "call_openrouter", fake_call)

    base = ["--outputs", str(tmp_path / "out")]
    assert cli.main(["pair", "x", *base, "--issues", str(issues), "--packs",
                     str(tmp_path / "packs"), "--cache", str(tmp_path / "c")]) == 0
    assert cli.main(["show-pair", "x", *base]) == 0
    reading_key_allowed["on"] = True
    assert cli.main(["pair-score", "x", *base, "--packs", str(tmp_path / "packs"),
                     "--comparisons", str(tmp_path / "none")]) == 0
    labels = tmp_path / "labels.csv"
    labels.write_text("instance_id,drift,drift_detectable,dev_tests_fail\nx,yes,yes,no\n")
    target = tmp_path / "p.csv"
    assert cli.main(["pair-table", "x", *base, "--labels", str(labels), "--csv", str(target)]) == 0
    row = next(csv.DictReader(target.open()))
    assert float(row["pair_disagreement"]) == pytest.approx(0.1875) and row["drift"] == "yes"


def test_ambiguity_not_in_checklist_is_dropped_without_a_repair_call():
    spec = {**SPEC, "items": [i for i in SPEC["items"] if i["type"] != "AMB"]}
    model = Script(answer())          # answer() still carries the template's AMB-1
    record = build_pair("x", ISSUE, spec, {"A": INTENT_A, "B": INTENT_B}, model)
    assert record["status"] == "ok" and len(model.calls) == 1
    assert "dropped ambiguity 'AMB-1': not an AMB item in the checklist" in record["normalised"]
    assert record["arms"]["A"]["ambiguities"] == []
