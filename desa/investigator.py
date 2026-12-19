"""Tier-2 investigator: the Stage 2 code analysis agent (all its tools) on the base repo WITH THE CANDIDATE PATCH
applied, with an unpatched copy for comparison (never gold). One agent per review; each reviewer request is a new
user turn in the same conversation; it answers with evidence (code lines, tool-result excerpts) and a factual
summary via `report`, not a verdict. Up to `rounds_per_request` investigation rounds per request.
"""
import hashlib
import json
import re
import shlex
import time
from pathlib import Path
from typing import Optional

import yaml

from code_analysis.agent import EVIDENCE, CodeAnalysisAgent, _fn, RUNTIME_NAMES
from code_analysis.cli import load_cfg as load_ca_cfg, load_reproduction, ROOT as CA_ROOT
from code_analysis.executor import compare_fingerprints, py_fingerprint_local, py_fingerprint_remote
from desa.generate import PKG, ROOT
from desa.runner import apply_patch, version_patch
from fault_localization.llm import LLMError, RoleConfig

S = {"type": "string"}
REPORT = _fn("report", "Answer the current request: a short factual summary of what the evidence shows (no verdict "
             "on drift) and the ids of the evidence items that support it.",
             {"summary": S, "evidence_ids": {"type": "array", "items": S}, "unclear": S}, ["summary", "evidence_ids"])


def effort_ladder(rc):
    """Reasoning efforts to try for one turn: the configured one twice, then medium, then low (2026-12-13: DeepSeek
    sometimes spends the whole max_tokens on reasoning and returns nothing, finish_reason=length; a lower effort
    ends that). Each entry is a RoleConfig."""
    import dataclasses
    out = [rc, rc]
    for eff in ("medium", "low"):
        if rc.reasoning not in (None, "none", eff) and (eff != "medium" or rc.reasoning == "high"):
            out.append(dataclasses.replace(rc, reasoning=eff))
    return out


def cited_ids(obj) -> set:
    """Every id under an 'evidence_ids' key anywhere in a report (top level, findings, rules, changes)."""
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "evidence_ids" and isinstance(v, list):
                out |= {str(x).strip().strip("[]") for x in v}
            else:
                out |= cited_ids(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= cited_ids(v)
    return out


def load_prompt(name="investigator.md"):
    text = (PKG / "prompts" / name).read_text(encoding="utf-8")
    parts = re.split(r"^=== (SYSTEM|USER) ===$", text, flags=re.M)
    sec = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
    return sec["SYSTEM"], sec["USER"], re.search(r"prompt_version:\s*(\S+)", text).group(1), hashlib.sha256(text.encode()).hexdigest()


def start_benzi_on(ca_cfg, repo: Path, ex, notes):
    bc = ca_cfg["benzi"]
    if not bc.get("enabled") or not repo.is_dir():
        notes["benzi"] = "off: disabled or no local copy at " + str(repo)
        return None
    skip = set(ca_cfg["sandbox"].get("allowed_head_changes") or [])
    cmp = compare_fingerprints(py_fingerprint_local(str(repo), skip), py_fingerprint_remote(ex, skip))
    notes["benzi_fingerprint"] = {k: v for k, v in cmp.items() if k in ("same", "only_local", "only_sandbox", "different")}
    if not cmp["same"]:
        notes["benzi"] = "off: local candidate copy differs from the sandbox"
        return None
    from code_analysis.benzi import BenziClient
    cmd = [c.replace("{repo}", str(repo)) for c in bc["command"]]
    cwd = (bc.get("cwd") or "").replace("{repo}", str(repo)) or None
    client = BenziClient(cmd, cwd, bc["allowlist"], bc.get("timeout_seconds", 120))
    try:
        client.start()
    except Exception as e:
        notes["benzi"] = f"off: could not start ({type(e).__name__}: {e})"
        client.close()
        return None
    notes["benzi"] = "on (candidate copy)"
    return client


class Investigator:
    def __init__(self, cfg, iid, inst, client, make_executor=None, no_exec=False):
        self.cfg, self.iid, self.inst, self.client = cfg, iid, inst, client
        self.no_exec = no_exec                   # ablation R-noexec (2026-12-18): no runtime tools
        R = cfg["review"]
        self.rounds = int(R["rounds_per_request"])
        self.rc = RoleConfig(**R["investigator"])
        self.ca_cfg = load_ca_cfg(None)
        self.notes, self.started = {}, False
        self.make_executor = make_executor
        self.log = []
        self.final_tool = REPORT                 # subclasses (desa/regression.py) use their own final tool
        self.request_prefix = "REQUEST from the reviewer:\n"

    def _start(self):
        from code_analysis.executor import ModalExecutor
        ca = self.ca_cfg
        self.ex = (self.make_executor or (lambda: ModalExecutor(self.iid, ca["sandbox"], self.inst["base_commit"])))()
        hist = self.ex.prepare_history()
        if hist.get("problems"):
            raise RuntimeError(f"git history not clean: {hist['problems']}")
        build = self.ex.install_tools()
        self.notes["index_build"] = (build["stdout"] + build["stderr"]).strip()[-200:]
        self.buggy = f"{self.ex.work_dir}/buggy_repo"
        self.ex.run(f"rm -rf {self.buggy} && cp -a {shlex.quote(self.ex.repo_dir)} {self.buggy} && rm -rf {self.buggy}/.git", timeout=900)
        patch = version_patch(self.cfg, self.iid, "candidate", self.inst)
        ap = apply_patch(self.ex, patch)
        if not ap["applied"]:
            raise RuntimeError(f"candidate patch did not apply: {ap.get('error')}")
        build = self.ex.install_tools()          # index the patched tree
        self.notes["index_build_patched"] = (build["stdout"] + build["stderr"]).strip()[-200:]
        rep, writes = load_reproduction(self.ca_cfg, self.iid)
        scripts = []
        for wpath, content in writes.items():
            path = self.ex.repro_dir + wpath[len("/tmp/repro"):]
            self.ex.write_file(path, content)
            scripts.append(path)
        self.benzi = start_benzi_on(self.ca_cfg, ROOT / self.ca_cfg["paths"]["work"] / self.iid / "candidate", self.ex, self.notes)
        acfg = dict(self.ca_cfg["agent"])
        self.agent = CodeAnalysisAgent(executor=self.ex, client=self.client, rc=self.rc, cfg=acfg, instance=self.inst,
                                       reproduction=None, scripts=scripts, hints=[], benzi=self.benzi)
        system, user, self.version, self.sha = load_prompt("investigator_noexec.md" if self.no_exec else "investigator.md")
        groups = self.agent.tool_groups_text().replace("finish", "report")
        if self.no_exec:
            groups = "\n".join(l for l in groups.splitlines() if not l.startswith("- Runtime:"))
            groups = groups.replace(" -- confirm with search_code or a trace", " -- confirm with search_code").replace(
                " Where Benzi suggests execute_from, use trace_execution (execute_from is not available).", "")
        intro = (user.replace("{REPO}", self.ex.repo_dir).replace("{BUGGY}", self.buggy)
                 .replace("{TOOL_GROUPS}", groups)
                 .replace("{ROUNDS}", str(self.rounds)).replace("{ISSUE}", self.inst["problem_statement"])
                 .replace("{PATCH}", patch).replace("{SCRIPT}", ", ".join(scripts) or "(none)"))
        self.messages = [{"role": "system", "content": system}, {"role": "user", "content": intro}]
        self.tools = [t for t in self.agent.tools(True) if t["function"]["name"] != "finish"] + [REPORT]
        if self.no_exec:
            self.tools = [t for t in self.tools if t["function"]["name"] not in RUNTIME_NAMES]
        self.started = True

    def ask(self, request: str) -> dict:
        t0 = time.time()
        if not self.started:
            try:
                self._start()
            except Exception as e:
                self.started = None
                self.notes["start_error"] = f"{type(e).__name__}: {e}"
        if not self.started:
            return {"request": request, "error": "investigation unavailable: " + self.notes.get("start_error", "")}
        n_ev0 = len(self.agent.evidence)
        self.messages.append({"role": "user", "content": f"{self.request_prefix}{request}"})
        rounds, report, ended, errors = 0, None, None, []
        final = False
        while ended is None:
            fname = self.final_tool["function"]["name"]
            tools = [self.final_tool] if final else self.tools
            choice = {"type": "function", "function": {"name": fname}} if final else None
            turn = None
            for rc in effort_ladder(self.rc):
                try:
                    kw = {"tool_choice": choice} if choice else {}
                    turn = self.client.chat_tools(self.messages, tools, rc, role="desa_investigator", prompt_hash=self.sha, **kw)
                    if rc.reasoning != self.rc.reasoning:
                        errors.append(f"turn answered with reasoning effort {rc.reasoning} (fallback)")
                    break
                except LLMError as e:
                    errors.append(str(e)[:1000])
            if turn is None:
                ended = "llm_error"
                break
            self.messages.append(turn.message)
            if not turn.tool_calls:
                if final:
                    ended = "no_report"
                    break
                self.messages.append({"role": "user", "content": f"Use a tool, or call {fname}."})
                final = rounds >= self.rounds
                continue
            names = [c["name"] for c in turn.tool_calls]
            if any(n not in ("add_evidence", "add_tool_evidence", fname) for n in names):
                rounds += 1
            for call in turn.tool_calls:
                try:
                    args = json.loads(call["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                if not isinstance(args, dict):
                    result = "Error: arguments are not a JSON object."
                elif call["name"] == fname:
                    report, ended, result = args, "report", "Recorded."
                elif call["name"] == "add_evidence":
                    result = self.agent.add_evidence(args, rounds)
                elif call["name"] == "add_tool_evidence":
                    result = self.agent.add_tool_evidence(args, rounds)
                elif final:
                    result = f"Error: rounds for this request are used up; call {fname}."
                elif self.no_exec and call["name"] in RUNTIME_NAMES:
                    result = "Error: running code is not available in this session; read the code instead."
                    self.blocked = getattr(self, "blocked", 0) + 1
                else:
                    result, _ = self.agent.call_tool(call["name"], args)
                self.messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if ended is None and rounds >= self.rounds and not final:
                final = True
                self.messages.append({"role": "user", "content": "That was the last investigation round for this "
                                      f"request. Record evidence, then call {fname}."})
        ids = cited_ids(report)
        new = self.agent.evidence[n_ev0:]
        cited = [e for e in self.agent.evidence if e["id"] in ids]
        # agents also cite raw tool results (C-ids) instead of recording evidence: keep those results too
        cited += [{"id": cid, "kind": "tool_result", "tool": self.agent.results[cid]["tool"],
                   "tool_args": self.agent.results[cid]["args"], "content": self.agent.results[cid]["text"][:6000]}
                  for cid in sorted(ids, key=lambda x: (len(x), x)) if cid in getattr(self.agent, "results", {})]
        out = {"request": request, "ended_by": ended, "rounds": rounds, "report": report,
               "summary": (report or {}).get("summary"),
               "unclear": (report or {}).get("unclear"), "evidence": cited or new, "new_evidence_ids": [e["id"] for e in new],
               "errors": errors, "seconds": round(time.time() - t0, 1)}
        self.log.append(out)
        return out

    def close(self):
        if self.started:
            if getattr(self, "benzi", None):
                self.benzi.close()
            self.ex.close()


def render_answer(ans: dict, limit_chars: int) -> str:
    if ans.get("error"):
        return ans["error"]
    parts = [f"Investigator summary ({ans['ended_by']}, {ans['rounds']} rounds): {ans.get('summary')}"]
    if ans.get("unclear"):
        parts.append(f"Unclear: {ans['unclear']}")
    for e in ans["evidence"]:
        where = (f"{e.get('file')}:{e.get('start_line')}-{e.get('end_line')}" if e.get("kind") == "code" else
                 f"tool result {e['id']} ({e.get('tool')})" if e.get("kind") == "tool_result" else
                 f"excerpt of {e.get('result_id')} ({e.get('tool')}{', ' + e['exercises'] if e.get('exercises') else ''})")
        parts.append(f"[{e['id']}] {where} — {e.get('note', '')}\n{e.get('content', '')}")
    s = "\n\n".join(parts)
    return s if len(s) <= limit_chars else s[:limit_chars] + "\n… [cut; ask for specific evidence ids]"
