"""End-to-end run with a scripted LLM (no API calls)."""
import json

import yaml

from fault_localization.agent import Localizer
from fault_localization.cli import PKG
from fault_localization.llm import Response, RoleConfig, Totals
from fault_localization.tests.fixture_repo import build


class FakeClient:
    def __init__(self, searcher_answers, conclusion=None, idle=None):
        self.answers = list(searcher_answers)
        self.conclusion = conclusion or json.dumps({"bug_locations": []})
        self.idle = idle
        self.totals = Totals()
        self.searcher_msgs = []
        self.scored = []

    def chat(self, messages, rc, *, role, prompt_hash, json_mode, variant=None, force=False):
        self.totals.calls += 1
        if role == "scorer":
            code = messages[2]["content"]
            self.scored.append(code.splitlines()[0])
            return Response("90" if "round_money" in code or "def total" in code else "10",
                            False, 0, {}, None, None, "stop", "k")
        self.searcher_msgs.append(messages)
        if "CONCLUSION step" in messages[-1]["content"]:
            text = self.conclusion
        elif self.answers:
            text = self.answers.pop(0)
        else:
            text = self.idle or step("idle", [], [])
        return Response(text, False, 0, {}, None, None, "stop", "k")


def step(obs, pbs, actions):
    return json.dumps({"observation_feedback": obs, "potential_bug_locations": pbs,
                       "new_search_actions": [{"action": a, "action_input": i} for a, i in actions]})


def cfg(**over):
    c = yaml.safe_load((PKG / "config" / "default.yaml").read_text())
    c["search"].update(over)
    return c


RC = RoleConfig(model="fake/model")
PB = [{"file_path": "shop/billing/invoice.py", "class_name": "Invoice", "method_name": "total"}]


def test_full_loop(tmp_path):
    repo = build(tmp_path / "r")
    answers = [
        step("start", [], [("search_class", {"class_name": "Invoice"})]),      # -> disambiguation
        step("two Invoice classes", [], [("search_class", {"class_name": "Invoice"})]),  # repeat: count up
        step("look at invoice", PB, []),
        "not json at all",                                                       # repaired next
    ]
    fc = FakeClient(answers, conclusion=json.dumps({"bug_locations": PB + [
        {"file_path": "shop/utils.py", "class_name": "Nope", "method_name": "zz"}]}), idle=step("x", PB, []))
    log = tmp_path / "traj.jsonl"
    loc = Localizer(repo_path=str(repo), problem_statement="Invoice.total adds tax twice", cfg=cfg(max_steps=30),
                    client=fc, searcher_rc=RC, scorer_rc=RC, log_path=log)
    res = loc.run()
    steps = [json.loads(l) for l in log.read_text().splitlines()]
    executed = [e for s in steps for e in s.get("executed", [])]
    # disambiguation of search_class pushed both files' Invoice classes with priority 2
    assert executed[0] == "search_class(class_name='Invoice')"
    assert "search_class(class_name='Invoice', file_path='shop/billing/invoice.py')" in executed
    # class decomposition scored methods and pushed total (score 90 > 75) but not render (10)
    pushed = [p for s in steps for d in s.get("decomposition", []) for p in d["pushed"]]
    assert any("method_name='total'" in p for p in pushed)
    assert not any("method_name='render'" in p for p in pushed)
    assert any("[related file]" in p for p in pushed)
    # the repeated LLM proposal was counted, not queued twice
    assert steps[1]["proposed"][0] == {"action": "search_class(class_name='Invoice')", "queued": False, "count": 2}
    # context: method closest to the PB comes first
    ctx_uids = [c["uid"] for c in [s for s in steps if s.get("context")][-1]["context"]]
    assert ctx_uids[0] == "shop/billing/invoice.py::Invoice::total"
    # JSON repair used
    assert any(len(s.get("attempts", [])) == 2 and "parse_error" in s["attempts"][0] for s in steps)
    # conclusion: bad method blanked
    assert res["bug_locations"][0] == PB[0]
    assert res["bug_locations"][1]["method_name"] == ""
    assert res["stop_reason"] in ("queue_empty", "max_steps")
    # prompt layout: system, instruction, issue, observations..., context..., queue, format
    m = fc.searcher_msgs[3]
    assert m[0]["role"] == "system" and "search_method_in_class" in m[0]["content"]
    assert m[1]["content"].startswith("Please provide observation feedback")
    assert m[2]["content"].startswith("<Problem Statement>")
    assert m[-1]["content"].startswith("Please generate next REGULAR step")


def test_hints_and_queue_empty(tmp_path):
    repo = build(tmp_path / "r")
    fc = FakeClient([step("s", [], [])])
    loc = Localizer(repo_path=str(repo), problem_statement="p", cfg=cfg(), client=fc, searcher_rc=RC,
                    scorer_rc=RC, hints=[{"keyword": "apply", "file_path": "shop/billing/invoice.py",
                                          "class_name": "Discount"}])
    res = loc.run()
    first = fc.searcher_msgs[0]
    assert "Suspicious Keyword from Tracer" in first[1]["content"] and "apply" in first[1]["content"]
    assert loc.log[0]["executed"] == ["search_method_in_class(class_name='Discount', file_path='shop/billing/invoice.py', method_name='apply')"]
    assert res["stop_reason"] == "queue_empty" or res["explore_steps"] >= 2


def test_max_steps_and_fallback(tmp_path):
    repo = build(tmp_path / "r")
    answers = [step("s", PB, [("search_callable", {"query_name": "round_money"})])]
    fc = FakeClient(answers, conclusion="bad")
    loc = Localizer(repo_path=str(repo), problem_statement="p", cfg=cfg(max_steps=1), client=fc,
                    searcher_rc=RC, scorer_rc=RC)
    res = loc.run()
    assert res["stop_reason"] == "max_steps"
    assert res["bug_locations_source"] == "context_fallback"
    assert res["bug_locations"] == [{"file_path": "shop/utils.py", "class_name": "", "method_name": "round_money"}]


def test_conclusion_after_failed_step(tmp_path):
    from fault_localization.llm import LLMError
    repo = build(tmp_path / "r")

    class Failing(FakeClient):
        def chat(self, messages, rc, *, role, prompt_hash, json_mode, variant=None, force=False):
            if role == "searcher" and "CONCLUSION step" not in messages[-1]["content"] and self.searcher_msgs:
                self.searcher_msgs.append(messages)
                raise LLMError("finish_reason='length'")
            return super().chat(messages, rc, role=role, prompt_hash=prompt_hash, json_mode=json_mode)

    fc = Failing([step("s", PB, [("search_callable", {"query_name": "round_money"})])],
                 conclusion=json.dumps({"bug_locations": PB}))
    loc = Localizer(repo_path=str(repo), problem_statement="p", cfg=cfg(), client=fc, searcher_rc=RC, scorer_rc=RC)
    res = loc.run()
    assert res["stop_reason"] == "step_failed"
    assert res["bug_locations_source"] == "llm" and res["bug_locations"] == PB
