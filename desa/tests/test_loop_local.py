"""desa.loop without Modal or an LLM: local git repo, LocalExecutor, scripted anchor / adversary answers."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from code_analysis.executor import LocalExecutor
from desa.loop import Loop, compress, counts, elements, enough_new, evidence_ranges, is_test_file, min_text
import desa.loop as LP

CORE = '''def get_value(x):
    return x


def get_many(xs):
    out = []
    for x in xs:
        out.append(get_value(x))
    return out
'''
REPRO = "from pkg.core import get_value\nprint('value:', get_value(None))\nprint('BUG_REPRODUCED')\n"
HEAD = "from desa_obs import case, observe\nfrom pkg.core import get_value, get_many\n"


def mk(tid, cat, script, exps):
    return {"id": tid, "title": tid, "category": cat, "evidence": ["E1"], "level": "behaviour", "basis": "stated",
            "allowed_variation": "", "unspecified": "", "expectations": exps, "script": HEAD + script}


MC = lambda obs: {"id": "X1", "kind": "must_change", "obs": obs, "on_fix": {"op": "eq", "value": 10},
                  "on_buggy": {"op": "is_none"}}
KEEP = {"id": "X2", "kind": "must_not_break", "obs": "five", "on_fix": {"op": "eq", "value": 5}, "on_buggy": None}

ANCHOR = [
    {"tests": [mk("A1", "bug_revealing", "case('none', lambda: get_value(None))\n", [MC("none")]),
               mk("A_bad", "bug_revealing", "import no_such_module\n", [MC("x")]),
               {"id": "A_nokey", "category": "bug_revealing", "script": "x"}]},
    {"tests": [mk("A2", "bug_revealing", "case('n2', lambda: get_value(None))\ncase('five', lambda: get_value(5))\n",
                    [MC("n2"), KEEP])]},
]
ADVERSARY = [
    {"test": mk("ADV1", "bug_revealing", "case('again', lambda: get_value(None))\n", [MC("again")])},
    {"test": mk("ADV2", "bug_revealing", "case('many', lambda: get_many([None])[0])\n", [MC("many")])},
]


class FakeClient:
    def __init__(self):
        self.answers = {"desa_anchor": list(ANCHOR), "desa_adversary": list(ADVERSARY)}
        self.seen = {"desa_anchor": [], "desa_adversary": []}
        self.totals = SimpleNamespace(cost_usd=0.0)

    def chat(self, conv, rc, role, prompt_hash, json_mode, force=False):
        self.seen[role].append(json.loads(json.dumps(conv)))
        if not self.answers[role]:
            raise ValueError("no more scripted answers")
        return SimpleNamespace(text=json.dumps(self.answers[role].pop(0)))


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    (r / "pkg").mkdir(parents=True)
    (r / "pkg" / "__init__.py").write_text("")
    (r / "pkg" / "core.py").write_text(CORE)
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *args], cwd=r, check=True, capture_output=True)
    return r


def cfg():
    import yaml
    c = yaml.safe_load((LP.PKG / "config" / "default.yaml").read_text())
    c["runner"]["timeout"] = 60
    c["runner"]["max_trace_events"] = 20000
    c["loop"]["min_adversary"] = 1
    return c


def test_loop_end_to_end(repo, tmp_path):
    client = FakeClient()
    evidence = [{"id": "E1", "role": "diagnostic", "file": "pkg/core.py", "start_line": 1, "end_line": 2,
                 "note": "returns x unchanged", "content": "def get_value(x):\n    return x"}]
    named = [{"file": "pkg/core.py", "class": None, "method": "get_value"}]
    out = tmp_path / "out"
    loop = Loop(cfg(), "x__x-1", "get_value(None) should return 10", evidence, named, REPRO, client,
                lambda: LocalExecutor(str(repo), str(tmp_path / "scratch")), out)
    suite = loop.run()
    ids = [t["id"] for t in suite["inputs"]]
    assert ids == ["T0", "A1", "A2", "ADV2"]
    assert suite["status"] == "met"
    assert suite["counts"] == {"must_change": 3, "must_not_break": 1, "adversary": 1}
    assert suite["focus"][0] == "pkg/core.py::get_value"
    adv = [e for e in loop.log if e["step"] == "adversary"]
    assert [e["outcome"] for e in adv] == ["surface_variant", "kept"]
    assert adv[0]["same_path_as"] in ("T0", "A1", "A2")
    assert adv[1]["new_by_part"] == {"focus_callers": 1}                       # get_many -> get_value: a new call site
    assert not any(x.startswith("functions|") for x in adv[1]["new_elements"])    # new functions alone do not count
    # anchor round 2 was told what was dropped and why, and what is still needed
    fb = client.seen["desa_anchor"][1][-1]["content"]
    assert "A_bad: DROPPED (broken" in fb and "A_nokey: REJECTED" in fb and "1 more test(s) with a valid must_not_break" in fb
    # the adversary saw every suite test with its path, and the surface-variant feedback
    first = client.seen["desa_adversary"][0][1]["content"]
    assert "### A2 [anchor]" in first and "focus functions reached: 1" in first and "pkg/core.py::get_value (lines 2)" in first
    assert "surface variant" in client.seen["desa_adversary"][1][-1]["content"]
    # outputs are runner-compatible
    s = json.loads((out / "suite.json").read_text())
    assert all((out / x["file"]).exists() for x in s["inputs"])
    assert json.loads((out / "paths.json").read_text())["ADV2"]["focus_callers"]


def test_surface_streak_stops(repo, tmp_path, monkeypatch):
    client = FakeClient()
    same = {"test": mk("S", "bug_revealing", "case('s', lambda: get_value(None))\n", [MC("s")])}
    client.answers["desa_adversary"] = []
    for i in range(6):
        t = json.loads(json.dumps(same))
        t["test"]["id"] = f"S{i}"
        client.answers["desa_adversary"].append(t)
    loop = Loop(cfg(), "x__x-1", "issue", [], [{"file": "pkg/core.py", "class": None, "method": "get_value"}], REPRO,
                client, lambda: LocalExecutor(str(repo), str(tmp_path / "scratch")), tmp_path / "out")
    suite = loop.run()
    adv = [e for e in loop.log if e["step"] == "adversary"]
    assert [e["outcome"] for e in adv] == ["surface_variant"] * 3
    assert suite["status"] == "below minimum"


def test_helpers():
    assert compress([3, 1, 2, 7, 9, 8]) == "1-3,7-9"
    assert is_test_file("tests/schema/tests.py") and is_test_file("xarray/tests/test_x.py")
    assert not is_test_file("django/db/models/query.py")
    assert elements({"functions": ["a"], "focus_lines": ["a:1"]}, ["functions"]) == {"functions|a"}
    assert counts([{"role": "adversary", "expectations": [{"kind": "must_change"}]}])["adversary"] == 1


def test_evidence_ranges_auditor_additions():
    ev = [{"id": "E1", "file": "a.py", "start_line": 3, "end_line": 5},
          {"id": "E2", "file": None, "start_line": None, "result_id": "C2", "content": "output"},
          {"id": "A1", "added_by": "auditor", "file": "b.py", "line_numbers": [9, 10],
           "content": "b.py:9| def f():\nb.py:10|     pass\nc.py:40| x = 1\nc.py:41| y = 2\nc.py:50| z"},
          {"id": "A2", "added_by": "auditor", "file": "d.py", "line_numbers": [7, 8], "content": "no prefixes"},
          {"id": "A3", "added_by": "auditor", "file": None, "result_id": "C9", "content": "run output"}]
    assert evidence_ranges(ev) == [
        {"file": "a.py", "start": 3, "end": 5}, {"file": "b.py", "start": 9, "end": 10},
        {"file": "c.py", "start": 40, "end": 41}, {"file": "c.py", "start": 50, "end": 50},
        {"file": "d.py", "start": 7, "end": 8}]


def test_minimum_new_path():
    m = {"focus_callers": 1, "focus_lines": 3}
    assert enough_new({"focus_callers": 1}, m) and enough_new({"focus_lines": 3}, m)
    assert not enough_new({"focus_lines": 2}, m) and not enough_new({"functions": 9}, m) and not enough_new({}, m)
    assert enough_new({"functions": 1}, {}) and not enough_new({}, {})
    assert min_text(m) == "at least 1 new call site(s) into a focus function or at least 3 new line(s) in the focus functions"


def test_two_adversary_tests_needed(repo, tmp_path):
    client = FakeClient()
    client.answers["desa_adversary"].append(
        {"test": mk("ADV3", "preservation", "case('five_many', lambda: get_many([5]))\n",
                    [{"id": "X1", "kind": "must_not_break", "obs": "five_many", "on_fix": {"op": "eq", "value": [5]},
                      "on_buggy": None}])})
    c = cfg()
    c["loop"]["min_adversary"] = 2
    loop = Loop(c, "x__x-1", "issue", [], [{"file": "pkg/core.py", "class": None, "method": "get_value"}], REPRO,
                client, lambda: LocalExecutor(str(repo), str(tmp_path / "scratch")), tmp_path / "out")
    suite = loop.run()
    adv = [e for e in loop.log if e["step"] == "adversary"]
    # ADV1 surface variant, ADV2 kept (new call site from get_many), ADV3 same call site -> surface variant; tries run out
    assert [e["outcome"] for e in adv][:3] == ["surface_variant", "kept", "surface_variant"]
    assert [e["outcome"] for e in adv][3:] == ["rejected"] * 3                  # no more answers: tries run out
    assert suite["counts"]["adversary"] == 1 and suite["status"] == "below minimum"
