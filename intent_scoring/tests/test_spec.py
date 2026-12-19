import json
from pathlib import Path

import pytest

from intent_scoring import cli
from intent_scoring.prompt import MAX_ITEMS
from intent_scoring.spec import Reply, WEIGHTS, build_spec, grounded, validate_spec

ISSUE = """xr.where with scalar fails when `keep_attrs=True`
The call raises IndexError: list index out of range
The workaround is to pass keep_attrs=False"""


def item(id_, quote="raises IndexError", basis="explicit", **extra):
    kind = id_.split("-")[0]
    if kind == "STATE":
        extra.setdefault("state_kind", "existing")
    return {"id": id_, "type": kind, "statement": f"statement {id_}",
            "issue_quote": quote, "basis": basis, **extra}


def reply(obj):
    return Reply(obj if isinstance(obj, str) else json.dumps(obj), False, 0.0)


class Script:
    """Fake model: returns scripted replies and records every call."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, prompt, *, system, variant):
        self.calls.append({"prompt": prompt, "system": system, "variant": variant})
        return self.replies.pop(0)


# --- grounding -------------------------------------------------------------

@pytest.mark.parametrize("quote", [
    "raises IndexError",                       # exact
    "keep_attrs=True",                         # code ticks dropped
    "THE WORKAROUND   is to pass",             # case and whitespace
])
def test_grounded_accepts_exact_and_normalised(quote):
    assert grounded(quote, ISSUE)


@pytest.mark.parametrize("quote", [
    "", "   ", None,
    "xr.where ... IndexError",                 # ellipsis join: not allowed here
    "raises an IndexError",                    # paraphrase
])
def test_grounded_rejects_ellipsis_paraphrase_and_empty(quote):
    assert not grounded(quote, ISSUE)


def test_grounded_handles_traceback_line_numbers():
    source = "-> 1812     keep_attrs = lambda attrs, context: attrs[1]"
    assert grounded("keep_attrs = lambda attrs, context: attrs[1]", source)


# --- validation ------------------------------------------------------------

def test_valid_spec_is_kept_with_weights():
    raw = {"items": [item("FIX-1"), item("STATE-1", quote="keep_attrs=False"),
                     item("AMB-1", options=["a", "b"])]}
    kept, dropped, errors = validate_spec(raw, ISSUE)
    assert not dropped and not errors
    assert [i["weight"] for i in kept] == [WEIGHTS["FIX"], WEIGHTS["STATE"], WEIGHTS["AMB"]]
    assert kept[2]["options"] == ["a", "b"]
    assert "options" not in kept[0]


@pytest.mark.parametrize("bad, reason", [
    (item("FIX-2", quote="not in the issue"), "issue_quote"),
    (item("AMB-1", options=["only one"]), "2-4 distinct options"),
    (item("AMB-1", options=["same", "same "]), "2-4 distinct options"),
    (item("AMB-1"), "AMB options"),
    ({**item("FIX-2"), "type": "RULE"}, "does not match type"),
    (item("FIX-1"), "used twice"),
    ({**item("PRES-1"), "basis": "assumed"}, "basis"),
    ({**item("FIX-2"), "statement": " "}, "statement is empty"),
    ("not an object", "not a JSON object"),
    (item("STATE-1", state_kind="maybe"), "state_kind"),
    ({k: v for k, v in item("STATE-1").items() if k != "state_kind"}, "state_kind"),
])
def test_bad_items_are_dropped_with_a_reason(bad, reason):
    kept, dropped, errors = validate_spec({"items": [item("FIX-1"), bad]}, ISSUE)
    assert [i["id"] for i in kept] == ["FIX-1"]
    assert len(dropped) == 1 and any(reason in r for r in dropped[0]["reasons"])
    assert not errors


def test_spec_level_errors():
    assert validate_spec({"items": [item("PRES-1")]}, ISSUE)[2] == ["no valid FIX or RULE item"]
    many = {"items": [item(f"FIX-{n}") for n in range(1, MAX_ITEMS + 2)]}
    assert any("maximum" in e for e in validate_spec(many, ISSUE)[2])
    assert validate_spec(["items"], ISSUE)[2]


# --- build_spec ------------------------------------------------------------

def test_clean_answer_needs_no_repair():
    model = Script(reply({"items": [item("FIX-1")]}))
    record = build_spec("x", ISSUE, model)
    assert record["status"] == "ok" and len(model.calls) == 1
    assert record["repair"]["used"] is False and record["responses"]["repair"] is None
    assert record["counts"]["FIX"] == 1


def test_one_repair_round_fixes_a_bad_quote():
    model = Script(reply({"items": [item("FIX-1", quote="made up")]}),
                   reply({"items": [item("FIX-1")]}))
    record = build_spec("x", ISSUE, model, variant="run2")
    assert record["status"] == "ok" and not record["dropped"]
    assert len(model.calls) == 2
    assert model.calls[1]["variant"] == "run2-repair-1"
    assert "FIX-1: issue_quote is not an exact excerpt" in model.calls[1]["prompt"]
    assert "no valid FIX or RULE item" in record["repair"]["first_round_errors"]


def test_item_still_bad_after_repair_is_dropped_not_fatal():
    bad = item("PRES-1", quote="made up")
    model = Script(reply({"items": [item("FIX-1"), bad]}),
                   reply({"items": [item("FIX-1"), bad]}))
    record = build_spec("x", ISSUE, model)
    assert record["status"] == "ok"
    assert [i["id"] for i in record["items"]] == ["FIX-1"]
    assert record["dropped"][0]["item"]["id"] == "PRES-1"


def test_spec_failure_after_repair_is_invalid():
    model = Script(reply("no json here"), reply({"items": [item("PRES-1")]}))
    record = build_spec("x", ISSUE, model)
    assert record["status"] == "invalid"
    assert record["errors"] == ["no valid FIX or RULE item"]
    assert "final_response_text" in record


def test_unparseable_repair_keeps_first_round_result():
    model = Script(reply({"items": [item("FIX-1"), item("PRES-1", quote="made up")]}),
                   reply("garbage"))
    record = build_spec("x", ISSUE, model)
    assert record["status"] == "ok" and record["repair"]["parsed"] is False
    assert [i["id"] for i in record["items"]] == ["FIX-1"]


def test_spec_hash_tracks_items():
    one = build_spec("x", ISSUE, Script(reply({"items": [item("FIX-1")]})))
    two = build_spec("x", ISSUE, Script(reply({"items": [item("FIX-1"), item("RULE-1")]})))
    assert one["spec_sha256"] != two["spec_sha256"]


# --- CLI -------------------------------------------------------------------

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    issues = tmp_path / "issues.jsonl"
    issues.write_text(json.dumps({"instance_id": "x", "problem_statement": ISSUE,
                                  "hints_text": "SECRET HINT: patch line 7"}) + "\n")
    seen = []

    def fake_call(prompt, *, system, variant, **kwargs):
        seen.append({"prompt": prompt, "variant": variant, **kwargs})
        from intent_comparison.transport import Response
        return Response(json.dumps({"items": [item("FIX-1")]}), False, 1.0)

    monkeypatch.setattr(cli, "call_openrouter", fake_call)
    base = ["--outputs", str(tmp_path / "out"), "--issues", str(issues),
            "--cache", str(tmp_path / "cache")]
    return tmp_path, base, seen


def test_cli_writes_spec_without_hints_and_retires_old(workspace):
    tmp_path, base, seen = workspace
    assert cli.main(["spec", "x", *base]) == 0
    out = tmp_path / "out" / "intent_scoring" / "x" / "intent_spec.json"
    record = json.loads(out.read_text())
    assert record["status"] == "ok" and record["model"] == "z-ai/glm-5.3"
    assert "SECRET HINT" not in seen[0]["prompt"]
    assert seen[0]["max_tokens"] == 65536 and seen[0]["reasoning_effort"] == "high"

    assert cli.main(["spec", "x", *base]) == 0
    assert len(list((out.parent / "superseded").glob("intent_spec_*.json"))) == 1


def test_cli_variant_writes_separate_file(workspace):
    tmp_path, base, seen = workspace
    assert cli.main(["spec", "x", *base, "--variant", "run2"]) == 0
    assert (tmp_path / "out" / "intent_scoring" / "x" / "intent_spec_run2.json").exists()
    assert seen[0]["variant"] == "run2"


def test_expects_decides_how_silence_is_scored():
    raw = {"items": [item("FIX-1"), item("RULE-1"), item("STATE-1", state_kind="new"),
                     item("STATE-2", state_kind="existing"), item("PRES-1"),
                     item("AMB-1", options=["a", "b"])]}
    kept, dropped, errors = validate_spec(raw, ISSUE)
    assert not dropped and not errors
    assert {i["id"]: i["expects"] for i in kept} == {
        "FIX-1": "change", "RULE-1": "change", "STATE-1": "change",
        "STATE-2": "keep", "PRES-1": "keep", "AMB-1": "compare"}
    assert "state_kind" not in kept[0] and kept[2]["state_kind"] == "new"


def test_record_counts_expectations():
    record = build_spec("x", ISSUE, Script(reply({"items": [item("FIX-1"), item("PRES-1")]})))
    assert record["expects"] == {"change": 1, "keep": 1, "compare": 0}


# --- option settings (v6) ---------------------------------------------------

from intent_scoring.spec import check_option_states


def kept_items(*ids):
    raw = {"items": [item(i) for i in ids]}
    return validate_spec(raw, ISSUE)[0]


def setting(name, cover, default=False):
    return {"state": name, "default": default, "covered_by": cover}


def test_no_option_needs_no_settings():
    states, problems = check_option_states({"items": [], "option_states": []}, kept_items("FIX-1"))
    assert states == [] and problems == []
    # a missing key is treated as an empty list
    assert check_option_states({"items": []}, kept_items("FIX-1")) == ([], [])


def test_complete_one_to_one_settings_pass():
    kept = kept_items("RULE-1", "STATE-1", "STATE-2")
    raw = {"option_states": [setting("absent", "STATE-1", True),
                             setting("no arguments", "STATE-2"),
                             setting("a list", "RULE-1")]}
    states, problems = check_option_states(raw, kept)
    assert problems == [] and len(states) == 3


@pytest.mark.parametrize("entries, expected", [
    # the default setting is missing
    ([setting("no arguments", "STATE-1"), setting("a list", "RULE-1")], "absent/default/OFF"),
    # one setting is covered by a STATE item and nothing points at STATE-2
    ([setting("absent", "STATE-1", True), setting("a list", "RULE-1")], "STATE-2 is not the item"),
    # one item covers two settings
    ([setting("absent", "STATE-1", True), setting("off", "STATE-1"),
      setting("a list", "STATE-2")], "covers two settings"),
    # covered_by points at nothing
    ([setting("absent", "STATE-9", True), setting("x", "STATE-1"),
      setting("y", "STATE-2")], "not a kept item id"),
    # PRES may not cover a setting
    ([setting("absent", "PRES-1", True), setting("x", "STATE-1"),
      setting("y", "STATE-2")], "not PRES"),
])
def test_settings_problems_are_reported(entries, expected):
    kept = kept_items("RULE-1", "STATE-1", "STATE-2", "PRES-1")
    _, problems = check_option_states({"option_states": entries}, kept)
    assert any(expected in p for p in problems), problems


def test_state_items_without_any_settings_list_are_reported():
    _, problems = check_option_states({"option_states": []}, kept_items("FIX-1", "STATE-1"))
    assert any("STATE-1 is not the item" in p for p in problems)


def test_settings_problem_triggers_repair_and_is_fixed():
    first = {"items": [item("RULE-1"), item("STATE-1")],
             "option_states": [setting("no arguments", "STATE-1"), setting("a list", "RULE-1")]}
    second = {"items": [item("RULE-1"), item("STATE-1"), item("STATE-2")],
              "option_states": [setting("absent", "STATE-2", True),
                                setting("no arguments", "STATE-1"), setting("a list", "RULE-1")]}
    model = Script(reply(first), reply(second))
    record = build_spec("x", ISSUE, model)
    assert len(model.calls) == 2
    assert "option_states does not list the absent/default/OFF setting" in model.calls[1]["prompt"]
    assert record["status"] == "ok" and record["warnings"] == []
    assert [s["covered_by"] for s in record["option_states"]] == ["STATE-2", "STATE-1", "RULE-1"]


def test_unresolved_settings_problem_is_a_warning_not_a_failure():
    bad = {"items": [item("RULE-1"), item("STATE-1")],
           "option_states": [setting("no arguments", "STATE-1"), setting("a list", "RULE-1")]}
    record = build_spec("x", ISSUE, Script(reply(bad), reply(bad)))
    assert record["status"] == "ok" and len(record["items"]) == 2
    assert record["warnings"] == ["option_states does not list the absent/default/OFF setting"]


def test_quoted_booleans_are_accepted():
    kept = kept_items("RULE-1", "STATE-1")
    raw = {"option_states": [{"state": "absent", "default": "true", "covered_by": "STATE-1"},
                             {"state": "a list", "default": "False", "covered_by": "RULE-1"}]}
    states, problems = check_option_states(raw, kept)
    assert problems == [] and [s["default"] for s in states] == [True, False]
