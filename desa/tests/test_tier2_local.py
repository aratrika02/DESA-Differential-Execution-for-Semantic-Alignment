"""Tier 2 without an LLM or Modal: the reviewer loop on real phase-2 traces (if present) with a scripted model and a
stand-in investigator; the investigator loop on a toy repo (LocalExecutor) with the real Stage 2 tool code."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from desa.generate import ROOT, load_cfg

IID = "django__django-14434"


def turn(*calls):
    tc = [{"id": f"c{i}", "name": n, "arguments": json.dumps(a)} for i, (n, a) in enumerate(calls)]
    return SimpleNamespace(message={"role": "assistant", "content": "", "tool_calls": tc}, tool_calls=tc, cached=False,
                           usage=None, served_provider=None, seconds=0, reasoning_chars=0)


class Scripted:
    def __init__(self, turns):
        self.turns, self.seen = list(turns), []
        self.totals = SimpleNamespace(cost_usd=0.0)

    def chat_tools(self, msgs, tools, rc, role, prompt_hash, tool_choice=None):
        self.seen.append((role, [t["function"]["name"] for t in tools], json.loads(json.dumps(msgs[-1]))))
        return self.turns.pop(0)


@pytest.mark.skipif(not (ROOT / "desa_out" / "phase2" / IID / "latest.txt").exists(), reason="no phase-2 run")
def test_reviewer_loop_on_real_traces(monkeypatch):
    import desa.runner as R
    monkeypatch.setattr(R, "ROOT", ROOT)                 # test_desa_local points it at "/" and does not reset it
    from desa.reviewer import Reviewer, build_first_message, load_prompt
    from desa.trace_view import TraceStore
    from desa.generate import load_instance
    cfg = load_cfg()
    ts = TraceStore(IID, cfg=cfg, gold_free=True)
    system, tpl, _, sha = load_prompt()
    first = build_first_message(cfg, IID, load_instance(cfg, IID), ts, tpl)
    assert "gold" not in first.lower() and "T3.F1" in first and "candidate passes all keys" not in first and "on_fix" not in first
    fake_inv = SimpleNamespace(ask=lambda req: {"request": req, "ended_by": "report", "rounds": 2, "summary": "checked",
                                               "unclear": None, "evidence": [{"id": "E1", "kind": "code", "file": "a.py",
                                               "start_line": 1, "end_line": 2, "note": "n", "content": "x = 1"}]})
    ev = next(l.ev for l in ts.lines("T3", "candidate") if "+1071" in l.text)
    client = Scripted([turn(("show_test", {"test": "T3"}), ("expand", {"fold": "T3.F1"})),
                       turn(("slice", {"test": "T3", "version": "candidate", "event": ev}), ("callgraph", {})),
                       turn(("investigate", {"request": "Does the PostgreSQL _index_columns override bypass the change?"})),
                       turn(("verdict", {"misaligned": "no", "confidence": 0.6, "reasoning": "r", "evidence": ["T3 #1"]}))])
    res = Reviewer(cfg, IID, client, ts, fake_inv).run(first, system, sha)
    assert res["ended_by"] == "verdict" and res["verdict"]["misaligned"] == "no" and res["investigations"] == 1
    tool_out = [m["content"] for m in res["messages"] if m.get("role") == "tool"]
    assert any("+1071" in t for t in tool_out) and any("table_name" in t for t in tool_out)
    assert any("[investigation I1]" in t and "[E1]" in t for t in tool_out)
    assert any("DIFFERS" in t or "→" in t for t in tool_out)


def test_investigator_loop_local(tmp_path):
    from code_analysis.agent import CodeAnalysisAgent
    from code_analysis.cli import load_cfg as load_ca_cfg
    from code_analysis.executor import LocalExecutor
    from desa.investigator import Investigator, REPORT, render_answer
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "core.py").write_text("def get_value(x):\n    return x or 10\n")
    for a in (["init", "-q"], ["add", "."], ["commit", "-qm", "b"]):
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *a], cwd=repo, check=True, capture_output=True)
    ex = LocalExecutor(str(repo), str(tmp_path / "s"))
    ex.run(f"mkdir -p {ex.work_dir} {ex.repro_dir}")
    cfg = load_cfg()
    client = Scripted([
        turn(("write_script", {"name": "zero.py", "content": "from pkg.core import get_value\nprint('zero ->', get_value(0))\n"})),
        turn(("run_python", {"script": f"{ex.work_dir}/zero.py"})),
        turn(("add_tool_evidence", {"result_id": "C2", "excerpt": "zero -> 10", "role": "diagnostic",
                                    "note": "0 is replaced by 10", "exercises": "real_code"})),
        turn(("report", {"summary": "get_value(0) returns 10 on the candidate", "evidence_ids": ["E1"]})),
    ])
    inv = Investigator(cfg, "x__x-1", {"instance_id": "x__x-1", "problem_statement": "p"}, client)
    inv.ex = ex
    inv.agent = CodeAnalysisAgent(executor=ex, client=client, rc=inv.rc, cfg=dict(inv.ca_cfg["agent"]),
                                  instance={"instance_id": "x__x-1", "problem_statement": "p"}, reproduction=None,
                                  scripts=[], hints=[], benzi=None)
    inv.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    inv.tools = [t for t in inv.agent.tools(True) if t["function"]["name"] != "finish"] + [REPORT]
    inv.sha, inv.started = "x", True
    ans = inv.ask("What does get_value(0) return on the candidate?")
    assert ans["ended_by"] == "report" and ans["rounds"] == 2
    assert ans["evidence"][0]["content"] == "zero -> 10"
    assert "zero -> 10" in render_answer(ans, 10000)
    assert "finish" not in client.seen[0][1] and "report" in client.seen[0][1]
