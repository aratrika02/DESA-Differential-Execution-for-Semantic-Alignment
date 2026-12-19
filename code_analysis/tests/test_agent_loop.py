"""Full agent loop with a scripted tool-calling LLM (no API calls)."""
import json

from fault_localization.llm import ToolTurn, Totals, LLMError
from code_analysis.tests.test_tools_local import agent, make_repo  # noqa: F401  (fixture)


def turn(*calls, content=""):
    tc = [{"id": f"id{i}", "name": n, "arguments": json.dumps(a)} for i, (n, a) in enumerate(calls)]
    msg = {"role": "assistant", "content": content}
    if tc:
        msg["tool_calls"] = [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in tc]
    return ToolTurn(msg, tc, "tool_calls" if tc else "stop", {"prompt_tokens": 1}, 0.0, {}, False, "Modal", "k")


class Scripted:
    def __init__(self, turns):
        self.turns = list(turns)
        self.totals = Totals()
        self.seen = []

    def chat_tools(self, messages, tools, rc, *, role, prompt_hash, force=False, tool_choice=None):
        self.seen.append(([t["function"]["name"] for t in tools], list(messages)))
        self.choices = getattr(self, "choices", []) + [tool_choice]
        if not self.turns:
            raise LLMError("out of turns")
        return self.turns.pop(0)


def test_loop(agent):
    script = agent.scripts[0]
    client = Scripted([
        turn(("get_symbol", {"name": "Box.double"}), ("trace_execution", {"mode": "function", "script": script})),
        turn(("add_evidence", {"file": "pkg/core.py", "start_line": 12, "end_line": 15, "role": "diagnostic", "note": "raises"}),
             ("add_tool_evidence", {"result_id": "C2", "excerpt": "UNCAUGHT (ended the program) ValueError: 'too big: 12'", "role": "diagnostic", "note": "crash", "exercises": "real_code"}),
             ("search_docs", {"text": "doubles"})),
        turn(("add_evidence", {"file": "docs.rst", "start_line": 1, "end_line": 1, "role": "specification", "note": "documented"}),
             ("finish", {"observed": "helper raises for y>10", "hypotheses": [{"statement": "limit check", "supporting": ["E1"]}],
                         "unclear": "", "inconclusive": False})),
    ])
    agent.client = client
    res = agent.run()
    assert res["ended_by"] == "finish" and res["rounds_used"] == 2
    assert [e["id"] for e in res["evidence"]] == ["E1", "E2", "E3"]
    assert [e["role"] for e in res["evidence"]] == ["diagnostic", "diagnostic", "specification"]
    assert res["report_hidden"]["observed"].startswith("helper raises")
    first = client.seen[0][1][1]["content"]
    assert "Box.double crashes for 6" in first and "pkg/core.py :: Box :: double" in first and script in first
    assert "trace_execution" in client.seen[0][0]
    tool_msgs = [m for m in res["messages"] if m["role"] == "tool"]
    assert tool_msgs[0]["content"].startswith("[C1]") and tool_msgs[1]["content"].startswith("[C2]")


def test_round_limit_and_wrapup(agent):
    agent.cfg["max_rounds"] = 1
    client = Scripted([
        turn(("search_method", {"m": "helper"})),
        turn(("search_method", {"m": "double"})),            # refused: rounds used up; only evidence tools offered
        turn(("finish", {"observed": "x"})),
    ])
    agent.client = client
    res = agent.run()
    assert res["ended_by"] == "finish"
    assert "search_method" not in client.seen[1][0]       # second turn only had evidence tools
    assert "rounds are used up" in [m for m in res["messages"] if m["role"] == "tool"][1]["content"]


def test_llm_error_ends(agent):
    agent.client = Scripted([])
    res = agent.run()
    assert res["ended_by"] == "llm_error" and len(res["llm_errors"]) == agent.cfg["llm_attempts"]


def test_forced_finish_after_wrapup(agent):
    agent.cfg["max_rounds"], agent.cfg["wrapup_turns"] = 1, 2
    ev = ("add_evidence", {"file": "pkg/core.py", "start_line": 12, "end_line": 15, "role": "diagnostic", "note": "x"})
    client = Scripted([
        turn(("search_method", {"m": "helper"})),
        turn(ev),                                   # wrap-up 1: evidence, no finish
        turn(("search_docs", {"text": "x"})),       # wrap-up 2: refused, still no finish
        turn(("finish", {"observed": "forced"})),   # final turn: only finish offered, and required
    ])
    agent.client = client
    res = agent.run()
    assert res["ended_by"] == "finish" and res["forced_finish"] is True
    assert client.seen[-1][0] == ["finish"]
    assert client.choices[-1] == {"type": "function", "function": {"name": "finish"}}
    assert client.choices[:-1] == [None, None, None]
    assert res["report_hidden"]["observed"] == "forced"


def test_no_finish_even_when_forced(agent):
    agent.cfg["max_rounds"], agent.cfg["wrapup_turns"] = 1, 1
    client = Scripted([turn(("search_method", {"m": "helper"})), turn(("search_docs", {"text": "x"})), turn()])
    agent.client = client
    res = agent.run()
    assert res["ended_by"] == "no_finish" and res["report_hidden"] is None


def test_evidence_reminder(agent):
    agent.cfg["max_rounds"], agent.cfg["evidence_reminder_every"] = 6, 2
    client = Scripted([turn(("search_method", {"m": "helper"})), turn(("search_method", {"m": "double"})),
                       turn(("search_docs", {"text": "x"})), turn(("finish", {"observed": "x"}))])
    agent.client = client
    res = agent.run()
    notes = [m["content"] for m in res["messages"] if m["role"] == "user" and m["content"].startswith("Status:")]
    assert notes == ["Status: round 2 of 6. 2 tool results so far (C1-C2); 0 evidence items recorded "
                     "(0 diagnostic, 0 specification). Record evidence for what you have found so far now, not at "
                     "the end: add_evidence for lines of code, tests or docs; add_tool_evidence for output of "
                     "run_python or trace_execution."]
