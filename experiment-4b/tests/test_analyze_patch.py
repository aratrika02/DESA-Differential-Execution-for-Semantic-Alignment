"""Offline test of the Part B patch-analysis loop: a local git repo stands in for /testbed,
a scripted fake LLM for GLM (same pattern as experiment-3/tests/test_retrieve_context.py)."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1] / "part_b"))
sys.path.insert(0, str(HERE.parents[2] / "experiment-3" / "stage_a"))
import analyze_patch as ap  # noqa: E402
from llm import ChatTurn  # noqa: E402

MOD = '''class Table:
    def __init__(self, name):
        self.name = name

    def references(self, other):
        return self.name == other


def helper(x):
    return Table(x).references(x)
'''
DIFF = '''diff --git a/pkg/core.py b/pkg/core.py
--- a/pkg/core.py
+++ b/pkg/core.py
@@ -4,4 +4,4 @@ class Table:
 
     def references(self, other):
-        return self.name == other
+        return str(self.name) == str(other)
 
'''


class LocalSandbox:
    def __init__(self):
        self.dir = tempfile.mkdtemp()
        p = Path(self.dir)
        (p / "pkg").mkdir()
        (p / "pkg" / "core.py").write_text(MOD)
        subprocess.run(["bash", "-lc", "git init -q && git config user.email a@b && git config user.name a"
                        " && git add -A && git commit -qm base"], cwd=self.dir, check=True)
        self.tmp = tempfile.mkdtemp()

    def run(self, cmd, timeout=120):
        cmd = cmd.replace("/tmp/acr", self.tmp + "/acr").replace("/tmp/candidate.diff", self.tmp + "/c.diff")
        p = subprocess.run(["bash", "-lc", cmd], cwd=self.dir, capture_output=True, text=True, timeout=timeout)
        return {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr, "seconds": 0}


def scripted(turns):
    turns = list(turns)
    seen = []

    def chat(messages, tools, **kw):
        seen.append({t["function"]["name"] for t in tools})
        calls = turns.pop(0) if turns else [("finish", {"report": "default"})]
        tc = [{"id": f"c{len(messages)}_{i}", "name": n, "arguments": json.dumps(a)} for i, (n, a) in enumerate(calls)]
        msg = {"role": "assistant", "content": ""}
        if tc:
            msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                  "function": {"name": c["name"], "arguments": c["arguments"]}} for c in tc]
        return ChatTurn(msg, tc, "tool_calls", None, 0.0, {"temperature": 0})
    chat.seen = seen
    return chat


CFG = {"model": "fake", "reasoning": "high", "max_tokens": 100, "max_attempts": 3, "max_iterations": 2,
       "wrapup_turns": 2, "max_evidence_items": None, "max_evidence_lines": 20, "show_limit": 5,
       "max_lines_per_result": 300, "output_chars_to_model": 12000, "max_no_tool_replies": 3}


def run(turns):
    sb = LocalSandbox()
    applied = ap.apply_patch(sb, DIFF, "git apply", sb.dir)
    assert applied["applied"], applied
    assert "str(self.name)" in (Path(sb.dir) / "pkg" / "core.py").read_text()
    chat = scripted(turns)
    rep, tr = ap.run_analysis(sb, "x", DIFF, applied, CFG, {"repo_dir": sb.dir}, llm_chat=chat, python_bin=sys.executable)
    return rep, tr, chat


def test_patched_code_is_searched_and_report_hidden():
    rep, tr, _ = run([
        [("search_method", {"m": "references"})],
        [("add_evidence", {"file": "pkg/core.py", "start_line": 5, "end_line": 6, "type": "source",
                           "role": "changed_code", "relevance": "r"}),
         ("finish", {"report": "references compares string forms"})]])
    assert rep["ended_by"] == "finish" and rep["agent_report_hidden"] == "references compares string forms"
    assert rep["evidence"][0]["evidence_id"] == "P1" and "str(self.name)" in rep["evidence"][0]["content"]
    assert rep["repo_changed_by_agent"] is False and rep["saw"] == "candidate patch only"
    assert "PATCH" not in tr["messages"][1]["content"][:20]


def test_bad_role_rejected_and_wrapup_limits_tools():
    rep, _, chat = run([
        [("search_method", {"m": "references"})],
        [("search_method", {"m": "helper"})],
        [("add_evidence", {"file": "pkg/core.py", "start_line": 9, "end_line": 10, "type": "source",
                           "role": "diagnostic", "relevance": "r"}), ("finish", {})],
        [("finish", {"report": "ok"})]])
    assert rep["rounds_used"] == 2 and rep["rejected_evidence"][0]["reason"].startswith("Error: role")
    assert "search_method" not in chat.seen[2] and rep["ended_by"] == "finish"


def test_bad_patch_not_applied():
    sb = LocalSandbox()
    assert ap.apply_patch(sb, DIFF.replace("self.name == other", "nothing"), "git apply", sb.dir)["applied"] is False
