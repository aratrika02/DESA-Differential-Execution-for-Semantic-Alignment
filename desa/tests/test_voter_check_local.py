"""desa.voter_check on hand-made files (no sandbox, no model)."""
import csv
import json

import desa.voter_check as V
from desa.voter_check import changed_lines, judge, rate


def run(obs, exit_code=0, stdout=""):
    return {"exit_code": exit_code, "timed_out": False, "observations": obs, "stdout": stdout, "stderr": ""}


T1 = {"id": "T1", "role": "anchor", "category": "bug_revealing", "expectations": [
    {"id": "X1", "kind": "must_change", "obs": "v", "on_fix": {"op": "eq", "value": 10}, "on_buggy": None},
    {"id": "X2", "kind": "must_not_break", "obs": "five", "on_fix": {"op": "eq", "value": 5}, "on_buggy": None}]}
SUITE = {"inputs": [T1]}

P1 = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1 +1 @@\n-x = 1\n+x  =  2\n"
P2 = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1,2 +1,2 @@\n-x = 1\n+x = 2\n \n"


def test_changed_lines_ignores_whitespace():
    assert changed_lines(P1) == changed_lines(P2)
    assert changed_lines("") == {}


def test_judge_maps_verdicts():
    res = {"inputs": {"T1": {"runs": [run({"v": 10, "five": 4})] * 2}}}
    t = judge(SUITE, res)[0]
    assert t["verdict"] == "fail"
    assert [c["verdict"] for c in t["checks"]] == ["pass", "fail"]
    assert t["checks"][1]["observed"] == 4
    assert judge(SUITE, {"inputs": {}})[0]["verdict"] == "no_run"
    flaky = judge(SUITE, {"inputs": {"T1": {"runs": [run({"v": 10, "five": 5}), run({"v": 9, "five": 5})]}}})[0]
    assert flaky["verdict"] == "flaky"


def test_rate_min_voters():
    assert rate(["pass", "pass", "fail", "flaky"], 3) == (0.667, 2, 3)
    assert rate(["pass", "fail"], 3) == (None, 1, 2)


def test_summarize_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "ROOT", tmp_path)
    cfg = {"paths": {"voter_check_out": "vc", "loop_out": "loop"}, "voter_check": {"min_voters": 3}}
    loop = tmp_path / "loop" / "I1"
    (loop / "ts" / "gold_check").mkdir(parents=True)
    (loop / "latest.txt").write_text("ts")
    (loop / "ts" / "suite.json").write_text(json.dumps(SUITE))
    (loop / "ts" / "gold_check" / "key_check.json").write_text(json.dumps({"results": [
        {"id": "T1", "verdict": "fails_gold", "checks": [{"id": "X1", "verdict": "ok"},
                                                         {"id": "X2", "verdict": "breaks_on_gold"}]}]}))
    od = tmp_path / "vc"
    od.mkdir()
    # 4 voters: v1..v3 not gold copies, v4 a gold copy; X1: only v4 passes; X2: v1, v2, v3 pass
    obs = {"v1": {"v": 9, "five": 5}, "v2": {"v": 9, "five": 5}, "v3": {"v": 9, "five": 5}, "v4": {"v": 10, "five": 4}}
    rows = []
    for v, o in obs.items():
        rows.append({"instance_id": "I1", "voter": v, "status": "run", "gold_copy": str(v == "v4")})
        (od / "I1" / v).mkdir(parents=True)
        tests = judge(SUITE, {"inputs": {"T1": {"runs": [run(o)] * 2}}})
        (od / "I1" / v / "judged.json").write_text(json.dumps({"tests": tests}))
    rows.append({"instance_id": "I1", "voter": "v5", "status": "empty", "gold_copy": ""})
    with open(od / "voters.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    V.summarize(cfg)
    checks = {r["check"]: r for r in csv.DictReader(open(od / "checks.csv"))}
    assert checks["X1"]["rate_no_gold_copies"] == "0.0" and checks["X1"]["rate_all"] == "0.25"
    assert checks["X1"]["flag"] == "voters_fail_gold_passes"
    assert checks["X2"]["rate_no_gold_copies"] == "1.0" and checks["X2"]["flag"] == "voters_pass_gold_fails"
    t = next(csv.DictReader(open(od / "tests.csv")))
    assert t["abstain_empty"] == "1" and t["n_all"] == "4" and t["pass_all"] == "0"
