import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_b"))

import calculate_risk as cr  # noqa: E402
import infer_patch_behaviors as ib  # noqa: E402
import judge_hypotheses_direct as jd  # noqa: E402
import prepare_patch as pp  # noqa: E402

H = [{"id": "H1", "posterior": 0.8}, {"id": "H2", "posterior": 0.2}]


def raises(f):
    try:
        f()
    except ValueError:
        return True
    return False


def test_risk_handoff_cases():
    assert cr.calculate_risk(H, {"H1": "VIOLATED", "H2": "SATISFIED"})["risk"] == 0.8   # handoff example
    assert cr.calculate_risk(H, {"H1": "SATISFIED", "H2": "SATISFIED"})["risk"] == 0.0
    assert abs(cr.calculate_risk(H, {"H1": "VIOLATED", "H2": "VIOLATED"})["risk"] - 1.0) < 1e-12
    u = cr.calculate_risk(H, {"H1": "SATISFIED", "H2": "UNKNOWN"})
    assert u["risk"] is None and u["risk_lower"] == 0.0 and abs(u["risk_upper"] - 0.2) < 1e-12
    assert raises(lambda: cr.calculate_risk(H, {"H1": "VIOLATED"}))
    assert raises(lambda: cr.calculate_risk(H, {"H1": "BAD", "H2": "SATISFIED"}))


SRC = '''class A:
    x = 1

    def f(self):
        a = 1
        return a

    def g(self):
        return 2


def h():
    return 3
'''


def test_blocks_innermost():
    b = pp.blocks(SRC, [5, 13, 2])
    syms = [x["symbol"] for x in b]
    assert "A.f" in syms and "h" in syms and "A.<statement at line 2>" in syms and "A" not in syms


def test_edited_lines_anchor_before():
    diff = "@@ -4,3 +4,4 @@\n     def f(self):\n-        a = 1\n+        a = 2\n+        b = 3\n         return a\n"
    old, new = pp.edited_lines(diff)
    assert old == [5] and new == [4, 5, 6]
    assert [x["symbol"] for x in pp.blocks(SRC, old)] == ["A.f"]


CTX = {"files": [{"file": "a.py", "status": "modified", "before_line_count": 10, "after_line_count": 12}]}


def test_behavior_validation():
    ok = {"behaviors": [{"id": "b1", "condition": "c", "observed_in_code": "o", "effect": "e",
                         "code_references": [{"file": "a.py", "lines": [3, 4]}], "certainty": "code_supported"}]}
    assert ib.validate(ok, CTX) == []
    bad = {"behaviors": [{"id": "b1", "condition": "c", "observed_in_code": "o", "effect": "e",
                          "code_references": [{"file": "other.py", "lines": [3, 4]}], "certainty": "inferred"}]}
    assert ib.validate(bad, CTX)
    unknown_ok = {"behaviors": [{"id": "b1", "condition": "c", "observed_in_code": "o", "effect": "e",
                                 "code_references": [], "certainty": "unknown"}]}
    assert ib.validate(unknown_ok, CTX) == []


def test_judge_validation():
    good = {"judgment": "VIOLATED", "supporting_behavior_ids": [], "contradicting_behavior_ids": ["b1"],
            "code_references": [], "reason": "r"}
    assert jd.validate(good, {"b1"}, CTX) == []
    assert jd.validate(dict(good, contradicting_behavior_ids=[]), {"b1"}, CTX)       # no grounds
    assert jd.validate(dict(good, judgment="UNKNOWN"), {"b1"}, CTX)                  # binary only
    assert jd.validate(dict(good, contradicting_behavior_ids=["b9"]), {"b1"}, CTX)   # unknown id
    assert "0.8" not in jd.format_hypothesis({"description": "d", "prior": 0.8, "posterior": 0.8})
