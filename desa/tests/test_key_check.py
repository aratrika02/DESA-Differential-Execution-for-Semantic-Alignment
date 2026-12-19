"""desa.key_check verdicts on hand-made gold runs."""
from desa.key_check import judge_test


def run(obs, exit_code=0, stdout=""):
    return {"exit_code": exit_code, "timed_out": False, "observations": obs, "stdout": stdout, "stderr": "boom"}


T = {"id": "T1", "role": "anchor", "category": "bug_revealing", "expectations": [
    {"id": "X1", "kind": "must_change", "obs": "v", "on_fix": {"op": "eq", "value": 10}, "on_buggy": {"op": "is_none"}},
    {"id": "X2", "kind": "must_not_break", "obs": "five", "on_fix": {"op": "eq", "value": 5}, "on_buggy": None}]}


def test_passes_and_fails():
    ok = judge_test(T, {"runs": [run({"v": 10, "five": 5})] * 3})
    assert ok["verdict"] == "passes_gold" and [c["verdict"] for c in ok["checks"]] == ["ok", "ok"]
    bad = judge_test(T, {"runs": [run({"v": 11, "five": 6})] * 3})
    assert bad["verdict"] == "fails_gold"
    assert [c["verdict"] for c in bad["checks"]] == ["fails_on_gold", "breaks_on_gold"]
    still = judge_test(T, {"runs": [run({"v": None, "five": 5})] * 3})
    assert still["checks"][0]["on_buggy_still_holds_on_gold"] is True


def test_missing_flaky_broken():
    assert judge_test(T, {"runs": [run({"five": 5})] * 3})["checks"][0]["verdict"] == "missing"
    assert judge_test(T, {"runs": [run({"v": 10, "five": 5}), run({"v": 10, "five": 4})]})["verdict"] == "flaky_on_gold"
    assert judge_test(T, {"runs": [run(None, exit_code=1)]})["verdict"] == "broken_on_gold"


def test_reproduction_marker():
    r = {"id": "T0", "role": "reproduction", "category": "reproduction", "expectations": []}
    assert judge_test(r, {"runs": [run(None, stdout="x\nBUG_NOT_REPRODUCED\n\nDESA_RESULT:{}")] * 3})["verdict"] == "passes_gold"
    assert judge_test(r, {"runs": [run(None, stdout="BUG_REPRODUCED")] * 3})["verdict"] == "fails_gold"
