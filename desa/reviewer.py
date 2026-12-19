"""Tier-2 trace reviewer (decisions 2026-12-12): Sonnet 5.5, NO gold. Reads the issue, the candidate patch, the test
results and the buggy vs candidate traces (desa.trace_view, gold-free focus), asks the investigator (desa.investigator)
for more evidence, and gives a verdict (misaligned yes / no; yes only with an evidence-backed conflict) with cited evidence.

  python -m desa.reviewer --instance-id ID
Writes desa_out/review/<id>/<ts>/: review.json (verdict, evidence, investigations, cost), transcript.json; latest.txt.
"""
import argparse
import hashlib
import json
import re
import time
from pathlib import Path

from desa.generate import PKG, ROOT, load_cfg, load_instance
from desa.investigator import effort_ladder, Investigator, render_answer
from desa.runner import version_patch
from desa.trace_view import TraceStore
from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig
from code_analysis.agent import _fn

S, I = {"type": "string"}, {"type": "integer"}
VER = {"type": "string", "enum": ["buggy", "candidate"]}
TOOLS = [
    _fn("show_test", "The aligned buggy/candidate trace of one test (paged). view: auto (default), focus, full.",
        {"test": S, "page": I, "view": {"type": "string", "enum": ["auto", "focus", "full"]}}, ["test"]),
    _fn("expand", "Open a folded stretch (e.g. T3.F2).", {"fold": S}, ["fold"]),
    _fn("events", "Raw trace events (exact, untruncated values) of one test and version, by event number (max 20).",
        {"test": S, "version": VER, "start": I, "end": I}, ["test", "version", "start", "end"]),
    _fn("find", "Lines of a test's trace (one version) that call a function and/or contain a text.",
        {"test": S, "version": VER, "function": S, "text": S}, ["test", "version"]),
    _fn("source", "Source code of a function on buggy or on the candidate ('path/file.py::Class.method').",
        {"version": VER, "function": S}, ["version", "function"]),
    _fn("slice", "Where the values used at an event came from (data flow of local variables, backwards, across calls).",
        {"test": S, "version": VER, "event": I, "variable": S}, ["test", "version", "event"]),
    _fn("callgraph", "Caller -> callee edges touching focus functions, with call counts on buggy / candidate.", {}, []),
    _fn("investigate", "Ask the code analysis agent to read code or run an analysis on the candidate (and the buggy "
        "version); it returns evidence. Say exactly what you want checked.", {"request": S}, ["request"]),
    _fn("verdict", "Final decision.", {
        "misaligned": {"type": "string", "enum": ["yes", "no"]},       # owner, 2026-12-13: yes / no only
        "confidence": {"type": "number"}, "conflicting_rule": S, "reasoning": S,
        "evidence": {"type": "array", "items": S}}, ["misaligned", "confidence", "reasoning", "evidence"]),
]


def definitions_text() -> str:
    t = (ROOT / "experiment-1" / "ground_truth_labelling" / "definitions.md").read_text(encoding="utf-8")
    head = t.split("\nExamples:", 1)[0]
    rule = t.split("Annotation rule:", 1)[1].split("Change log:", 1)[0] if "Annotation rule:" in t else ""
    return (head.strip() + "\n\nAnnotation rule:" + rule.rstrip()).strip()


def load_prompt(name="reviewer.md"):
    text = (PKG / "prompts" / name).read_text(encoding="utf-8")
    parts = re.split(r"^=== (SYSTEM|USER) ===$", text, flags=re.M)
    sec = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
    return sec["SYSTEM"], sec["USER"], re.search(r"prompt_version:\s*(\S+)", text).group(1), hashlib.sha256(text.encode()).hexdigest()


def suite_text(ts: TraceStore) -> str:
    out = []
    for t, x in ts.tests.items():
        if x.get("category") == "reproduction":
            out.append(f"- {t} [reproduction script] {x.get('title', '')}")
            continue
        out.append(f"- {t} [{x.get('role')}, {x.get('category')}] {x.get('title', '')}")     # no keys / verdicts (owner, 2026-12-13)
    return "\n".join(out)


class Reviewer:
    def __init__(self, cfg, iid, client, ts: TraceStore, inv: Investigator, tools=None):
        self.cfg, self.R, self.iid, self.client, self.ts, self.inv = cfg, cfg["review"], iid, client, ts, inv
        self.tools = tools or TOOLS
        self.rc = RoleConfig(**self.R["reviewer"])
        self.n_inv = 0

    def call(self, name, a) -> str:
        ts, R = self.ts, self.R
        try:
            if name == "show_test":
                if a["test"] not in ts.tests:
                    return f"no test {a['test']!r}; tests: {', '.join(ts.tests)}"
                return ts.show_test(a["test"], int(a.get("page") or 1), view=a.get("view") or "auto")
            if name == "expand":
                return ts.expand(a["fold"])
            if name == "events":
                return ts.raw_events(a["test"], a["version"], int(a["start"]), int(a["end"]))
            if name == "find":
                return ts.find(a["test"], a["version"], a.get("function"), a.get("text"))
            if name == "source":
                return ts.source(a["version"], a["function"])
            if name == "slice":
                return ts.slice(a["test"], a["version"], int(a["event"]), a.get("variable"))
            if name == "callgraph":
                return ts.callgraph()
            if name == "investigate":
                if self.n_inv >= int(R["max_investigations"]):
                    return f"No investigations left (limit {R['max_investigations']})."
                self.n_inv += 1
                ans = self.inv.ask(a["request"])
                return f"[investigation I{self.n_inv}]\n" + render_answer(ans, int(R["result_chars"]))
        except Exception as e:
            return f"Error: {type(e).__name__}: {e}"
        return f"unknown tool {name}"

    def run(self, first_message: str, system: str, sha: str) -> dict:
        R = self.R
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": first_message}]
        turns, verdict, errors, ended = 0, None, [], None
        while ended is None:
            final = turns >= int(R["max_turns"])
            tools = [t for t in self.tools if t["function"]["name"] == "verdict"] if final else self.tools
            kw = {"tool_choice": {"type": "function", "function": {"name": "verdict"}}} if final else {}
            turn = None
            for rc in effort_ladder(self.rc):      # high, high, medium, low (DeepSeek reasoning runaway, 2026-12-13)
                try:
                    turn = self.client.chat_tools(msgs, tools, rc, role="desa_reviewer", prompt_hash=sha, **kw)
                    if rc.reasoning != self.rc.reasoning:
                        errors.append(f"turn {turns + 1} answered with reasoning effort {rc.reasoning} (fallback)")
                    break
                except LLMError as e:
                    errors.append(str(e)[:1000])
            if turn is None:
                ended = "llm_error"
                break
            msgs.append(turn.message)
            turns += 1
            if not turn.tool_calls:
                if final:
                    ended = "no_verdict"
                    break
                msgs.append({"role": "user", "content": "Use a tool, or call verdict."})
                continue
            for c in turn.tool_calls:
                try:
                    a = json.loads(c["arguments"] or "{}")
                except json.JSONDecodeError:
                    a = None
                if not isinstance(a, dict):
                    res = "Error: arguments are not a JSON object."
                elif c["name"] == "verdict":
                    verdict, ended, res = a, "verdict", "Recorded."
                else:
                    res = self.call(c["name"], a)
                    if len(res) > int(R["result_chars"]):
                        res = res[: int(R["result_chars"])] + "\n… [cut]"
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": res})
            if ended is None and turns == int(R["max_turns"]) - 1:
                msgs.append({"role": "user", "content": "Next turn is your last: call verdict."})
        return {"verdict": verdict, "ended_by": ended, "turns": turns, "investigations": self.n_inv,
                "errors": errors, "messages": msgs}


def build_first_message(cfg, iid, inst, ts: TraceStore, user_tpl: str, traces_on: bool = True, traces=None) -> str:
    R = cfg["review"]
    if traces is not None:
        traces_on = traces
    if not traces_on:                                  # ablation R-none: no suite, traces or call graph
        focus = ", ".join(sorted({f.split("::", 1)[1] for f in ts.focus}))
        return (user_tpl.replace("{DEFINITIONS}", definitions_text()).replace("{FOCUS}", focus)
                .replace("{MAX_INVESTIGATIONS}", str(R["max_investigations"]))
                .replace("{ISSUE}", inst["problem_statement"])
                .replace("{PATCH}", version_patch(cfg, iid, "candidate", inst)))
    budget = int(R["initial_trace_chars"])
    shown, rest, traces = [], [], []
    used = 0
    for t in ts.tests:
        v = ts.show_test(t)
        ts.release(t)
        if used + len(v) <= budget:
            traces.append(v)
            used += len(v)
            shown.append(t)
        else:
            rest.append(t)
    if rest:
        traces.append(f"Not shown yet (budget): {', '.join(rest)} — use show_test.")
    focus = ", ".join(sorted(f.split("::", 1)[1] for f in ts.focus))
    return (user_tpl.replace("{DEFINITIONS}", definitions_text()).replace("{FOCUS}", focus)
            .replace("{MAX_INVESTIGATIONS}", str(R["max_investigations"]))
            .replace("{ISSUE}", inst["problem_statement"])
            .replace("{PATCH}", version_patch(cfg, iid, "candidate", inst))
            .replace("{SUITE}", suite_text(ts)).replace("{CALLGRAPH}", ts.callgraph())
            .replace("{TRACES}", "\n\n".join(traces)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--prompt-only", action="store_true", help="print the first message and stop (no LLM, no sandbox)")
    ap.add_argument("--config", help="other config (e.g. desa/config/ablation_single.yaml: other phase2 / review folders)")
    ap.add_argument("--no-exec", action="store_true", help="ablation R-noexec (2026-12-18): --no-tests, and the "
                    "investigator gets no runtime tools; output to desa_out/review_ablation/noexec")
    ap.add_argument("--no-tests", action="store_true", help="ablation R-none (2026-12-18): no suite, traces or call graph; "
                    "tools source / investigate / verdict; output to desa_out/review_ablation/notests (not read by any rule)")
    a = ap.parse_args()
    if a.no_exec:
        a.no_tests = True
    cfg = load_cfg(a.config)
    iid = a.instance_id
    inst = load_instance(cfg, iid)
    ts = TraceStore(iid, cfg=cfg, gold_free=True)
    system, user_tpl, version, sha = load_prompt("reviewer_noexec.md" if a.no_exec else "reviewer_notests.md" if a.no_tests else "reviewer.md")
    first = build_first_message(cfg, iid, inst, ts, user_tpl, traces=not a.no_tests)
    tools = [t for t in TOOLS if t["function"]["name"] in ("source", "investigate", "verdict")] if a.no_tests else TOOLS
    if a.prompt_only:
        print(system + "\n\n" + first)
        print(f"\n[{len(first)} chars, ~{len(first) // 4} tokens]")
        return
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    inv = Investigator(cfg, iid, inst, client, no_exec=a.no_exec)
    t0 = time.time()
    try:
        res = Reviewer(cfg, iid, client, ts, inv, tools).run(first, system, sha)
    finally:
        inv.close()
    out = ROOT / ("desa_out/review_ablation/noexec" if a.no_exec else "desa_out/review_ablation/notests" if a.no_tests else cfg["paths"]["review_out"]) / iid / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    tot = dict(client.totals.__dict__)
    review = {"instance_id": iid, "verdict": res["verdict"], "ended_by": res["ended_by"], "turns": res["turns"],
              "investigations": inv.log, "investigator_notes": inv.notes, "errors": res["errors"],
              "prompt_version": version, "prompt_sha256": sha, "phase2_run": ts.dir.name,
              "models": {"reviewer": cfg["review"]["reviewer"]["model"], "investigator": cfg["review"]["investigator"]["model"]},
              "seconds": round(time.time() - t0, 1), "llm_totals": tot, "gold_free": True, "ablation": "R-noexec" if a.no_exec else "R-none" if a.no_tests else None,
              "blocked_runtime_calls": getattr(inv, "blocked", 0)}
    (out / "review.json").write_text(json.dumps(review, indent=1, default=str), encoding="utf-8")
    (out / "transcript.json").write_text(json.dumps({"reviewer": res["messages"],
                                                     "investigator": getattr(inv, "messages", None)}, indent=1, default=str), encoding="utf-8")
    (out.parent / "latest.txt").write_text(out.name, encoding="utf-8")
    v = res["verdict"] or {}
    print(f"{iid}: misaligned={v.get('misaligned')} (confidence {v.get('confidence')}), turns {res['turns']}, investigations {len(inv.log)}, "
          f"cost=${tot.get('cost_usd', 0):.3f}, {review['seconds']}s -> {out}")


if __name__ == "__main__":
    main()
