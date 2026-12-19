"""Tools through a local executor (no Modal, no LLM)."""
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from code_analysis.agent import CodeAnalysisAgent, lines_in_order
from code_analysis.executor import LocalExecutor

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "default.yaml").read_text())["agent"]


def make_repo(root: Path) -> Path:
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("")
    (root / "pkg" / "core.py").write_text(
        "class Box:\n"
        "    \"\"\"Holds a value.\"\"\"\n"
        "    def __init__(self, v):\n"
        "        self.v = v\n\n"
        "    def double(self):\n"
        "        x = self.v\n"
        "        x = x * 2\n"
        "        return helper(x)\n\n\n"
        "def helper(y):\n"
        "    if y > 10:\n"
        "        raise ValueError('too big: %d' % y)\n"
        "    return y + 1\n")
    (root / "docs.rst").write_text("Box.double doubles the value and adds one.\n")
    subprocess.run(["git", "init", "-q"], cwd=root)
    return root


@pytest.fixture
def agent(tmp_path):
    repo = make_repo(tmp_path / "repo")
    ex = LocalExecutor(str(repo), str(tmp_path / "scratch"))
    ex.install_tools()
    repro = f"{ex.repro_dir}/repro.py"
    ex.write_file(repro, "from pkg.core import Box\nprint(Box(3).double())\nprint(Box(6).double())\n")
    ag = CodeAnalysisAgent(executor=ex, client=None, rc=None, cfg=dict(CFG), instance={
        "instance_id": "x", "problem_statement": "Box.double crashes for 6"}, reproduction=None,
        scripts=[repro], hints=[{"file_path": "pkg/core.py", "class_name": "Box", "method_name": "double"}])
    return ag


def test_structural_new_apis(agent):
    t, cid = agent.call_tool("get_symbol", {"name": "Box.double"})
    assert cid == "C1" and "pkg/core.py:6| " in t and "return helper(x)" in t
    t, _ = agent.call_tool("get_symbol", {"name": "pkg/core.py::helper"})
    assert "def helper(y):" in t
    t, _ = agent.call_tool("get_file_skeleton", {"file": "pkg/core.py"})
    assert "class Box" in t and "method Box.double  [pkg/core.py:6-9]" in t and "function helper" in t
    t, _ = agent.call_tool("get_enclosing_scope", {"file": "pkg/core.py", "line": 8})
    assert "Innermost: method Box.double" in t
    t, _ = agent.call_tool("get_source", {"file": "pkg/core.py", "start": 12, "end": 13})
    assert t.splitlines()[1].startswith("pkg/core.py:12| def helper")
    t, _ = agent.call_tool("get_file_tree", {"depth": 1})
    assert "pkg/" in t and "core.py" in t
    t, _ = agent.call_tool("search_docs", {"text": "doubles"})
    assert "docs.rst:1|" in t


def test_dedupe(agent):
    _, c1 = agent.call_tool("search_method", {"m": "helper"})
    t, c2 = agent.call_tool("search_method", {"m": "helper"})
    assert c2 is None and t.startswith(f"Same call as {c1}")


def test_run_and_trace(agent):
    t, _ = agent.call_tool("run_python", {"script": agent.scripts[0]})
    assert "exit code: 1" in t and "7" in t and "ValueError: too big: 12" in t
    t, cid = agent.call_tool("trace_execution", {"mode": "function", "script": agent.scripts[0]})
    assert "UNCAUGHT (ended the program) ValueError" in t and "pkg/core.py:9 in double -> pkg/core.py:14 in helper" in t
    assert "pkg/core.py::Box.double x2" in t
    assert agent.traces[-1]["id"] == cid and agent.traces[-1]["raw"].count('"ev": "call"') > 3
    t, _ = agent.call_tool("trace_execution", {"mode": "variable", "script": agent.scripts[0],
                                               "functions": ["Box.double"], "watch": ["x"]})
    assert "pkg/core.py::Box.double:8 | before: x=3" in t and "x=12" in t
    t, _ = agent.call_tool("trace_execution", {"mode": "line", "script": agent.scripts[0]})
    assert t.startswith("[C") and "need files or functions" in t
    # object values are not repr'd: Box shown by type only
    _, _ = agent.call_tool("trace_execution", {"mode": "function", "script": agent.scripts[0], "functions": ["Box.double"]})
    assert "<Box at 0x" in agent.traces[-1]["raw"]


def test_write_script_and_module(agent):
    t, _ = agent.call_tool("write_script", {"name": "probe.py", "content": "from pkg.core import helper\nprint(helper(2))\n"})
    path = t.split("Written: ")[1]
    t, _ = agent.call_tool("run_python", {"script": path})
    assert "exit code: 0" in t and "3" in t
    t, _ = agent.call_tool("write_script", {"name": "../evil.py", "content": "x"})
    assert t.startswith("[C") and "plain file name" in t
    t, _ = agent.call_tool("run_python", {"module": "json.tool", "args": ["--help"]})
    assert "exit code: 0" in t
    t, _ = agent.call_tool("list_scripts", {})
    assert "probe.py" in t and "repro.py" in t


def test_evidence(agent):
    assert agent.add_evidence({"file": "pkg/core.py", "start_line": 12, "end_line": 15, "role": "diagnostic",
                               "note": "raises"}, 1).startswith("Added as E1")
    assert "duplicate" in agent.add_evidence({"file": "pkg/core.py", "start_line": 12, "end_line": 15,
                                              "role": "diagnostic", "note": "x"}, 1)
    assert agent.add_evidence({"file": "nope.py", "start_line": 1, "end_line": 2, "role": "diagnostic",
                               "note": "x"}, 1).startswith("Error")
    t, cid = agent.call_tool("trace_execution", {"mode": "function", "script": agent.scripts[0]})
    exc = "UNCAUGHT (ended the program) ValueError: 'too big: 12'"
    missing = agent.add_tool_evidence({"result_id": cid, "excerpt": exc, "role": "diagnostic", "note": "crash"}, 2)
    assert missing.startswith("Error") and "exercises" in missing          # runtime result: field required
    sim = agent.add_tool_evidence({"result_id": cid, "excerpt": exc, "role": "diagnostic", "note": "crash",
                                   "exercises": "simulated_logic"}, 2)
    assert "stands_in_for" in sim and sim.startswith("Error")
    ok = agent.add_tool_evidence({"result_id": cid, "excerpt": exc, "role": "diagnostic", "note": "crash",
                                  "exercises": "real_code"}, 2)
    assert ok.startswith("Added as E2"), ok
    assert agent.evidence[1]["exercises"] == "real_code"
    t2, cid2 = agent.call_tool("search_docs", {"text": "doubles"})
    plain = agent.add_tool_evidence({"result_id": cid2, "excerpt": "Box.double doubles the value and adds one.",
                                     "role": "specification", "note": "doc"}, 2)
    assert plain.startswith("Added as E3") and "exercises" not in agent.evidence[2]   # not needed for non-runtime
    simok = agent.add_tool_evidence({"result_id": cid, "excerpt": exc, "role": "diagnostic", "note": "sim",
                                     "exercises": "simulated_logic", "stands_in_for": "helper",
                                     "why_not_real": "test"}, 2)
    assert simok.startswith("Added as E4") and agent.evidence[3]["stands_in_for"] == "helper"
    bad = agent.add_tool_evidence({"result_id": cid, "excerpt": "uncaught KeyError", "role": "diagnostic",
                                   "note": "x"}, 2)
    assert bad.startswith("Error")
    assert agent.evidence[1]["tool"] == "trace_execution"


def test_lines_in_order():
    text = "a 1\nb 2\nc 3\n"
    assert lines_in_order("a 1\nc 3", text) and not lines_in_order("c 3\na 1", text) and not lines_in_order("", text)


def test_trace_lists_caught_exceptions(agent):
    # the script catches the error itself: nothing is uncaught, but the raise must still be reported
    agent.call_tool("write_script", {"name": "caught.py", "content":
        "from pkg.core import Box\n"
        "try:\n    Box(6).double()\nexcept ValueError as e:\n    print('caught', e)\n"
        "for i in range(100):\n    Box(1).double()\n"})
    path = [s for s in agent.written if s.endswith("caught.py")][0]
    t, _ = agent.call_tool("trace_execution", {"mode": "function", "script": path})
    assert "UNCAUGHT" not in t and "exit_code: 0" in t
    assert "exceptions raised in repo code (2 distinct" in t
    assert "ValueError at pkg/core.py::helper:14 x1: 'too big: 12'" in t
    assert "ValueError at pkg/core.py::Box.double:9 x1" in t      # passing through the caller
    # the raise is long before the last 80 events, so only the new section shows it
    tail = t.split("last ")[1]
    assert "RAISED" not in tail


def test_control_flow_exceptions_not_listed():
    from code_analysis.agent import raised_summary
    ev = [{"ev": "exception", "type": "GeneratorExit", "fn": "f", "line": 1, "message": ""},
          {"ev": "exception", "type": "StopIteration", "fn": "g", "line": 2, "message": ""},
          {"ev": "exception", "type": "KeyError", "fn": "h", "line": 3, "message": "'k'"}]
    out = raised_summary(ev)
    assert "(1 distinct" in out[0] and "KeyError at h:3 x1: 'k'" in out[1] and len(out) == 2


def test_get_source_scratch_and_ranges(agent):
    t, _ = agent.call_tool("get_source", {"file": agent.scripts[0], "start": 1, "end": 5})
    assert t.endswith(f"{agent.scripts[0]}:1| from pkg.core import Box\n{agent.scripts[0]}:2| print(Box(3).double())\n"
                      f"{agent.scripts[0]}:3| print(Box(6).double())")
    assert "invalid line range 404-155" in agent.call_tool("get_source", {"file": "pkg/core.py", "start": 404, "end": 155})[0]
    assert "past the end" in agent.call_tool("get_source", {"file": "pkg/core.py", "start": 500, "end": 510})[0]
    assert "pkg/core.py:3|" in agent.call_tool("get_source", {"file": "pkg/core.py", "start": 3, "end": 4})[0]


def test_trace_state_functions_and_dataflow(agent):
    t, _ = agent.call_tool("trace_execution", {"mode": "function", "script": agent.scripts[0],
                                               "state_functions": ["Box.double"], "dataflow": True})
    assert "inside pkg/core.py::Box.double line by line" in t
    assert "Box.double:7#" in t and "reads self<-call#" in t           # parameter: from the call
    assert "before: x=3" in t and "reads x<-L7#" in t                   # line 8 reads x set on line 7
    assert "::helper:" not in t.split("line by line", 1)[1]            # other functions: calls only
    t, _ = agent.call_tool("trace_execution", {"mode": "function", "script": agent.scripts[0], "dataflow": True})
    assert "dataflow needs line events" in t
    t, _ = agent.call_tool("trace_execution", {"mode": "line", "script": agent.scripts[0],
                                               "functions": ["Box.double"], "state_functions": ["Box.double"]})
    assert "state_functions is for function mode" in t
    t, _ = agent.call_tool("trace_execution", {"mode": "line", "script": agent.scripts[0],
                                               "functions": ["Box.double"], "dataflow": True})
    assert "reads x<-L7#" in t


def test_compact_trace_changed_in_place():
    from code_analysis.agent import compact_trace
    events = [{"ev": "call", "fn": "m.py::add", "line": 1, "depth": 0, "args": {"lst": "[1]"}, "caller": None},
              {"ev": "return", "fn": "m.py::add", "line": 2, "value": "None", "args_changed": {"lst": "[1, 2]"}}]
    t = compact_trace({"status": "completed", "functions_called_in_order": [["m.py::add", 1]]}, events, "function")
    assert "m.py::add changed in place: lst=[1, 2]" in t
