"""Auditor v2 without an LLM: candidate cutting, coverage, batching / undecided retry, additions."""
import json
from types import SimpleNamespace

from fault_localization.llm import Totals
from code_analysis.auditor import build_candidates, candidates_from_result, judge, tool_results

SRC = "\n".join([
    "pkg/a.py:10| class A:",
    "pkg/a.py:11|     x = 1",
    "pkg/a.py:12|     @property",
    "pkg/a.py:13|     def f(self):",
    "pkg/a.py:14|         return self.x",
    "pkg/a.py:15|     def g(self):",
    "pkg/a.py:16|         return 2",
    "/tmp/sdsl_work/probe.py:1| import pkg",
    "/tmp/sdsl_work/probe.py:2| print(pkg)",
])
DIFF = "\n".join([
    "commit abc", "diff --git a/pkg/b.py b/pkg/b.py", "--- a/pkg/b.py", "+++ b/pkg/b.py",
    "@@ -1,3 +1,5 @@ class B:", "     y = 2", "+    def h(self):", "+        return self.y", " ",
    "after the hunk"])
RUN = "$ python probe.py\nexit code: 1\n--- stdout ---\ncase 1\nFAIL IndexError\n\ncase 2\nOK {'a': 1}\nmore\n--- stderr ---\nTraceback\n  File x\nIndexError: boom"


def test_source_split_keeps_decorator_and_skips_scratch():
    c = candidates_from_result("C1", "get_source", SRC)
    assert [x["label"] for x in c] == ["pkg/a.py:10-11 (class A:)", "pkg/a.py:12-14 (def f)", "pkg/a.py:15-16 (def g)"]
    assert c[1]["text"].startswith("pkg/a.py:12|     @property") and c[1]["line_numbers"] == [12, 13, 14]
    assert all("/tmp/" not in x["text"] for x in c)


def test_diff_hunk_and_program_output():
    d = candidates_from_result("C2", "run_python", "$ python g.py\nexit code: 0\n--- stdout ---\n" + DIFF + "\n--- stderr ---\n")
    hunk = [x for x in d if x["kind"] == "diff"]
    assert len(hunk) == 1 and hunk[0]["file"] == "pkg/b.py" and "+    def h(self):" in hunk[0]["text"]
    r = candidates_from_result("C3", "run_python", RUN)
    assert [x["kind"] for x in r] == ["output", "stderr"]
    assert r[0]["text"] == "case 1\nFAIL IndexError\ncase 2\nOK {'a': 1}\nmore" and r[1]["text"].endswith("IndexError: boom")
    assert candidates_from_result("C4", "search_code", RUN) == []          # non-runtime: no output candidates


def test_coverage_and_ids():
    msgs = [{"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "function": {"name": "get_source", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "t1", "content": "[C1]\n" + SRC}]
    res = tool_results(msgs)
    ev = [{"id": "E1", "role": "diagnostic", "file": "pkg/a.py", "start_line": 12, "end_line": 14,
           "content": "    @property\n    def f(self):\n        return self.x", "note": "n"}]
    c = build_candidates(res, ev)
    assert [x["id"] for x in c] == ["K1", "K2"] and "def f" not in "".join(x["text"] for x in c)


class Fake:
    """Answers only the first candidate of each batch on the first round (to test the retry round)."""
    def __init__(self):
        self.totals, self.calls = Totals(), 0

    def chat(self, messages, rc, **kw):
        import re
        self.calls += 1
        ids = re.findall(r"^(K\d+) \[from", messages[1]["content"], re.M)
        if kw.get("variant") == "r0":
            ids = ids[:1]
        return SimpleNamespace(text=json.dumps({"decisions": [{"id": i, "keep": i == "K2", "role": "specification",
                                                               "why": "w"} for i in ids]}))


def test_judge_retries_undecided():
    cands = [{"id": f"K{i}", "result_id": "C1", "tool": "t", "label": "l", "text": "x" * 50} for i in (1, 2, 3)]
    client = Fake()
    dec, err = judge(client, None, "s", "{ISSUE}\n{EVIDENCE}\n{CANDIDATES}", "h", "issue", [], cands, 10_000, 1)
    assert sorted(dec) == ["K1", "K2", "K3"] and dec["K2"]["keep"] and not dec["K1"]["keep"] and client.calls == 2


def test_group_tests_and_diff_hunks():
    from code_analysis.auditor import group_candidates
    t = "\n".join([f"tests/t_x.py:{n}| " + ("    def test_%d(self):" % n if n % 3 == 1 else "        assert x") for n in range(1, 10)])
    c = group_candidates(candidates_from_result("C1", "get_source", t))
    assert len(c) == 1 and c[0]["line_numbers"] == list(range(1, 10))
    src = "\n".join([f"pkg/m.py:{n}| " + ("def f%d():" % n if n % 3 == 1 else "    return 1") for n in range(1, 7)])
    assert len(group_candidates(candidates_from_result("C2", "get_source", src))) == 2   # not a test file: kept apart
    two = DIFF.replace("after the hunk", "@@ -9,2 +9,3 @@\n     z = 1\n+    w = 2\n+    v = 3")
    d = [x for x in group_candidates(candidates_from_result("C3", "run_python", "--- stdout ---\n" + two)) if x["kind"] == "diff"]
    assert len(d) == 1 and "+    def h(self):" in d[0]["text"] and "+    v = 3" in d[0]["text"]


def test_near_duplicate_candidates_dropped():
    a = "\n".join(f"pkg/d.py:{n}|     line number {n} of the docstring text" for n in range(10, 40))
    b = "\n".join(f"pkg/d.py:{n}|     line number {n} of the docstring text" for n in range(11, 41))
    msgs = [{"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "function": {"name": "get_source", "arguments": "{}"}},
                                                                 {"id": "t2", "function": {"name": "get_source", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "t1", "content": "[C1]\n" + a},
            {"role": "tool", "tool_call_id": "t2", "content": "[C2]\n" + b}]
    c = build_candidates(tool_results(msgs), [])
    assert [(x["id"], x["result_id"]) for x in c] == [("K1", "C1")]
