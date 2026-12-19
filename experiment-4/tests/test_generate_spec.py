import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "part_a"))
import generate_spec as g  # noqa: E402

ISSUE = "Loading an empty config file raises KeyError.\nIt should return no settings."
EV = {"E1", "E2"}


def item(i, **kw):
    d = {"id": i, "statement": "s", "issue_quote": "Loading an empty config file", "basis": "explicit", "evidence_ids": []}
    d.update(kw)
    return d


def good():
    return {"preconditions": [item("PRE-1")],
            "postconditions": [item("POST-1", given=["PRE-1"], evidence_ids=["E1"])],
            "invariants": [item("INV-1", basis="inferred")]}


def test_valid():
    errors, warnings, spec = g.validate(good(), ISSUE, EV)
    assert errors == [] and warnings == []
    assert spec["postconditions"][0]["given"] == ["PRE-1"]


def test_quote_whitespace_ok_but_paraphrase_fails():
    a = good()
    a["invariants"][0]["issue_quote"] = "raises  KeyError.  It should"
    assert g.validate(a, ISSUE, EV)[0] == []
    a["invariants"][0]["issue_quote"] = "raises an error"
    assert any("verbatim" in e for e in g.validate(a, ISSUE, EV)[0])


def test_given_and_ids():
    a = good()
    a["postconditions"][0]["given"] = ["PRE-9"]
    a["invariants"][0]["id"] = "INVARIANT-1"
    a["preconditions"][0]["evidence_ids"] = ["E7"]
    errs = g.validate(a, ISSUE, EV)[0]
    assert any("unknown preconditions" in e for e in errs)
    assert any("bad id" in e for e in errs)
    assert any("unknown evidence ids" in e for e in errs)


def test_unused_pre_is_warning():
    a = good()
    a["preconditions"].append(item("PRE-2"))
    errors, warnings, _ = g.validate(a, ISSUE, EV)
    assert errors == [] and warnings == ["PRE-2 is not used by any postcondition"]


def test_evidence_split_by_role():
    ev = [{"evidence_id": "E1", "type": "execution_log", "role": "diagnostic", "command": "python r.py",
           "exit_code": 1, "content": "KeyError", "relevance": "note"},
          {"evidence_id": "E2", "type": "docstring", "role": "specification", "file_path": "a.py",
           "start_line": 1, "end_line": 2, "content": "returns settings", "relevance": "note"}]
    p = g.build_prompt("D:{DIAGNOSTIC_EVIDENCE}|S:{SPECIFICATION_EVIDENCE}|I:{ISSUE}", ISSUE, ev, False)
    d, s = p.split("|S:")
    assert "E1" in d and "E2" not in d and "E2" in s and "note" not in p


def test_zero_width_space_ignored():
    issue = "unless I'm missing something \u200bdocs indicate it should work"
    a = good()
    for k in ("preconditions", "postconditions", "invariants"):
        a[k][0]["issue_quote"] = "missing something docs indicate"
    assert g.validate(a, issue, EV)[0] == []
