"""Offline test of the AutoCodeRover-style tools and the retrieval loop:
a small local repo stands in for /testbed, a scripted fake LLM for GLM."""
import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

import retrieve_context as rc  # noqa: E402
from llm import ChatTurn  # noqa: E402

MOD = '''"""Module doc."""


class Table:
    """A table."""

    def __init__(self, name):
        self.name = name

    def references(self, other):
        """Return True if this table is other."""
        return self.name == other


def helper(x):
    return Table(x)
'''


class LocalSandbox:
    def __init__(self):
        self.dir = tempfile.mkdtemp()
        p = Path(self.dir)
        (p / "pkg").mkdir()
        (p / "pkg" / "core.py").write_text(MOD)
        (p / "docs").mkdir()
        (p / "docs" / "ref.rst").write_text("Tables\n======\n\nreferences() returns True for the same table.\n")
        (p / "tests").mkdir()
        (p / "tests" / "test_core.py").write_text("from pkg.core import Table\n\ndef test_ref():\n    assert Table('a').references('a')\n")
        subprocess.run(["bash", "-lc", "git init -q && git config user.email a@b && git config user.name a"
                        " && git add -A && git commit -qm base"], cwd=self.dir, check=True)
        self.acr = tempfile.mkdtemp()

    def run(self, cmd, timeout=120):
        cmd = cmd.replace("/tmp/acr", self.acr)
        p = subprocess.run(["bash", "-lc", cmd], cwd=self.dir, capture_output=True, text=True, timeout=timeout)
        return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "seconds": 0}


def scripted(turns):
    turns = list(turns)
    seen_tools = []

    def chat(messages, tools, **kw):
        seen_tools.append({t["function"]["name"] for t in tools})
        calls = turns.pop(0) if turns else [("finish", {})]
        tc = [{"id": f"c{len(messages)}_{i}", "name": n, "arguments": json.dumps(a)} for i, (n, a) in enumerate(calls)]
        msg = {"role": "assistant", "content": ""}
        if tc:
            msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                  "function": {"name": c["name"], "arguments": c["arguments"]}} for c in tc]
        return ChatTurn(msg, tc, "tool_calls", None, 0.0, {"temperature": 0})
    chat.seen_tools = seen_tools
    return chat


CFG = {"model": "fake", "reasoning": "high", "max_tokens": 100, "max_attempts": 3, "max_iterations": 6,
       "wrapup_turns": 2, "max_evidence_items": None, "max_evidence_lines": 5, "show_limit": 5,
       "max_lines_per_result": 300, "output_chars_to_model": 12000, "max_no_tool_replies": 3}
REPRO = {"status": "reproduced", "summary": "s",
         "commands": [{"index": 1, "command": "python t.py", "exit_code": 1, "stdout": "", "stderr": "Boom"}],
         "observations": [{"command_index": 1, "excerpt": "Boom", "verified": True},
                          {"command_index": 1, "excerpt": "made up", "verified": False}]}


def tool_out(transcript, call_id):
    return next(m["content"] for m in transcript["messages"] if m.get("tool_call_id") == call_id)


def test_tools_and_evidence():
    sb = LocalSandbox()
    llm = scripted([
        [("search_class", {"cls": "Table"}), ("search_method_in_class", {"m": "references", "cls": "Table"})],
        [("search_code", {"c": "Table("}), ("search_docs", {"text": "returns True"})],
        [("add_evidence", {"file": "pkg/core.py", "start_line": 10, "end_line": 12, "type": "source",
                           "role": "diagnostic", "relevance": "comparison"}),
         ("add_evidence", {"file": "pkg/core.py", "start_line": 10, "end_line": 12, "type": "source",
                           "role": "diagnostic", "relevance": "again"}),
         ("add_evidence", {"file": "pkg/core.py", "start_line": 1, "end_line": 16, "type": "source",
                           "role": "diagnostic", "relevance": "too long"}),
         ("add_evidence", {"file": ".git/config", "start_line": 1, "end_line": 2, "type": "source",
                           "role": "diagnostic", "relevance": "git"}),
         ("add_evidence", {"file": "docs/ref.rst", "start_line": 4, "end_line": 4, "type": "documentation",
                           "role": "specification", "relevance": "documented contract"})],
        [("finish", {"note": "enough"})],
    ])
    rep, tr = rc.run_retrieval(sb, {"instance_id": "x", "problem_statement": "Table.references wrong"},
                               REPRO, CFG, {"repo_dir": sb.dir}, llm, python_bin="python3")
    assert "indexed 1 classes, 4 functions" in rep["index_build"]
    calls = [m for m in tr["messages"] if m["role"] == "tool"]
    assert "Class signature" in calls[0]["content"] and "def references(self, other):" in calls[0]["content"]
    assert "return self.name == other" not in calls[0]["content"]          # signature only
    assert "return self.name == other" in calls[1]["content"]              # method body
    assert "docs/ref.rst:4|" in calls[3]["content"]
    ids = [(e["evidence_id"], e["source"], e["role"]) for e in rep["evidence"]]
    assert ids == [("E1", "reproduction", "diagnostic"), ("E2", "retrieval_agent", "diagnostic"),
                   ("E3", "retrieval_agent", "specification")]
    assert rep["evidence"][1]["content"] == MOD.splitlines()[9] + "\n" + MOD.splitlines()[10] + "\n" + MOD.splitlines()[11]
    assert len(rep["duplicates_dropped"]) == 1 and len(rep["rejected_evidence"]) == 2
    assert rep["M"] == 3 and rep["ended_by"] == "finish" and rep["rounds_used"] == 2
    assert rep["repo_changed"] is False


def test_round_limit_then_wrapup():
    sb = LocalSandbox()
    llm = scripted([[("search_method", {"m": "helper"})]] * 7 + [[("search_method", {"m": "helper"})]])
    rep, tr = rc.run_retrieval(sb, {"instance_id": "x", "problem_statement": "p"}, None, CFG,
                               {"repo_dir": sb.dir}, llm, python_bin="python3")
    assert rep["rounds_used"] == 6 and rep["ended_by"] == "wrapup_limit"
    assert "search_method" not in llm.seen_tools[6]                        # only evidence tools after round 6
    assert rep["M"] == 0 and rep["saw_reproduction"] is False
