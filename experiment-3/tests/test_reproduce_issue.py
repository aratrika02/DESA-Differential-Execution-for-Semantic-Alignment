"""Offline test of the reproduction loop: scripted fake LLM, local git repo as
the sandbox. Checks tool handling, observation verification, path guard,
repo restore and the time limit. No Modal, no API calls."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

import reproduce_issue as r  # noqa: E402
from llm import ChatTurn  # noqa: E402


class LocalSandbox:
    def __init__(self):
        self.dir = tempfile.mkdtemp()
        subprocess.run(["bash", "-lc", "git init -q && git config user.email a@b && "
                        "git config user.name a && echo 'x = 1' > mod.py && echo old > keep.txt "
                        "&& git add mod.py && git commit -qm base"], cwd=self.dir, check=True)

    def run(self, cmd, timeout=120):
        p = subprocess.run(["bash", "-lc", cmd], cwd=self.dir, capture_output=True, text=True,
                           timeout=timeout)
        return {"cmd": cmd, "exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
                "seconds": 0}


def scripted(turns):
    turns = list(turns)

    def chat(messages, tools, **kw):
        calls = turns.pop(0)
        if callable(calls):
            calls = calls()
        tc = [{"id": f"c{i}", "name": n, "arguments": json.dumps(a)} for i, (n, a) in enumerate(calls)]
        msg = {"role": "assistant", "content": ""}
        if tc:
            msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                  "function": {"name": c["name"], "arguments": c["arguments"]}} for c in tc]
        return ChatTurn(msg, tc, "tool_calls", None, 0.0, {"temperature": 0})
    return chat


def cfgs(limit=60):
    cfg = {"model": "fake", "reasoning": "high", "max_tokens": 100, "max_attempts": 3,
           "time_limit_seconds": limit, "command_timeout_seconds": 30,
           "output_chars_to_model": 8000, "max_no_tool_replies": 3,
           "repeat_nudge_after": 3, "final_turn_seconds": 0}
    return cfg


def test_full_loop():
    sb = LocalSandbox()
    inst = {"instance_id": "x", "problem_statement": "mod.x should be 2"}
    llm = scripted([
        [("write_file", {"path": "/tmp/repro/t.py", "content": "import sys; sys.path.insert(0,'.'); import mod; print('x is', mod.x)"})],
        [("write_file", {"path": "/etc/evil.py", "content": "x"})],
        [("run", {"command": "python3 /tmp/repro/t.py"})],
        [("run", {"command": "echo 'x = 5' > mod.py && echo new > junk.txt && echo y > keep.txt"})],
        [("finish", {"status": "reproduced", "summary": "x is 1",
                     "observations": [{"command_index": 1, "excerpt": "x is 1"},
                                      {"command_index": 1, "excerpt": "Traceback invented"}]})],
    ])
    report, transcript = r.run_reproduction(sb, inst, cfgs(), {"env_setup": "true", "repo_dir": sb.dir}, llm)
    assert report["status"] == "reproduced" and report["ended_by"] == "finish"
    assert [o["verified"] for o in report["observations"]] == [True, False]
    assert any("only be written under" in m.get("content", "") for m in transcript["messages"] if m["role"] == "tool")
    assert report["repo_restored"] is True
    assert sb.run("cat mod.py")["stdout"].strip() == "x = 1"
    assert sb.run("ls junk.txt")["exit_code"] != 0          # agent's new file removed
    assert sb.run("cat keep.txt")["stdout"].strip() == "y"  # pre-existing untracked file left alone (content as agent left it)


def test_time_limit_and_bad_status():
    sb = LocalSandbox()
    inst = {"instance_id": "x", "problem_statement": "p"}

    def slow():
        time.sleep(2.5)
        return [("run", {"command": "true"})]
    llm = scripted([slow, slow, slow])
    report, _ = r.run_reproduction(sb, inst, cfgs(limit=3), {"env_setup": "true", "repo_dir": sb.dir}, llm)
    assert report["ended_by"] == "time_limit" and report["status"] == "inconclusive"


def test_excerpt_lines_in_order():
    out = "Applying x...Traceback\n  File a.py\n  File b.py, line 3\n    bad()\nAttributeError: boom\n"
    assert r.excerpt_in_output("Applying x...Traceback\n  File b.py, line 3\nAttributeError: boom", out)
    assert not r.excerpt_in_output("AttributeError: boom\nApplying x...Traceback", out)     # wrong order
    assert not r.excerpt_in_output("File b.py ... AttributeError: boom", out)               # edited line
    assert not r.excerpt_in_output("AttributeError: invented", out)
    assert not r.excerpt_in_output("   ", out)


def test_repeat_nudge_and_final_turn():
    sb = LocalSandbox()
    inst = {"instance_id": "x", "problem_statement": "p"}
    offered = []

    def slow_run():
        time.sleep(1.2)
        return [("run", {"command": "echo same"})]
    turns = [slow_run] * 3 + [[("finish", {"status": "reproduced", "summary": "s",
                                          "observations": [{"command_index": 1, "excerpt": "same"}]})]]
    base = scripted(turns)

    def chat(messages, tools, **kw):
        offered.append([t["function"]["name"] for t in tools])
        return base(messages, tools, **kw)
    cfg = dict(cfgs(limit=5), final_turn_seconds=2)
    report, transcript = r.run_reproduction(sb, inst, cfg, {"env_setup": "true", "repo_dir": sb.dir}, chat)
    tool_msgs = [m["content"] for m in transcript["messages"] if m["role"] == "tool"]
    assert any("exact command 3 times" in m for m in tool_msgs)
    assert offered[-1] == ["finish"] and report["final_turn_used"] is True
    assert report["ended_by"] == "finish" and report["observations"][0]["verified"] is True
