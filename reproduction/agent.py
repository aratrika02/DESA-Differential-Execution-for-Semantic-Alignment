"""Reproducer agent (pipeline step 0): issue text -> code search -> ONE reproduction script, checked by reruns.

The agent sees only the issue (no hints, no patches, no SWE-bench tests). Tools: the Stage 2 structural
search tools (AutoCodeRover APIs, get_source, get_symbol, file tree / skeleton, enclosing scope) and runtime
tools (write_script, run_python, trace_execution, list_scripts), reused from code_analysis/agent.py, plus
finish. The script must print BUG_REPRODUCED or BUG_NOT_REPRODUCED as its last line.

After finish the harness copies the script to <repro_dir>/reproduce.py, puts the repository back as it was
at the start (only changes made during the run are undone), and runs the script `runs` times in fresh
processes (PYTHONHASHSEED=0, repository first on the import path). It passes only if every run exits 0 and
ends with BUG_REPRODUCED. If the agent said "reproduced" and the check failed, it is shown what the check saw
and may fix the script (max_check_retries), inside the same time / turn budget.

Final status: reproduced (agent said so and the check passed) | check_failed (agent said reproduced, check
failed, no tries left) | not_reproduced | environment_failure (agent's own status) | no_script | no_finish |
llm_error.
"""

from __future__ import annotations

import json
import re
import shlex
import time
from pathlib import Path
from typing import List, Optional

from code_analysis.agent import CodeAnalysisAgent, RUNTIME, STRUCTURAL, STRUCT_NAMES, RUNTIME_NAMES, clip
from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig

PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "reproducer.md"
STATUSES = ("reproduced", "not_reproduced", "environment_failure")
MARKERS = ("BUG_REPRODUCED", "BUG_NOT_REPRODUCED")
FINISH = {"type": "function", "function": {
    "name": "finish",
    "description": "Report the result and stop. The script is then rerun to check it.",
    "parameters": {"type": "object", "properties": {
        "script": {"type": "string", "description": "Path of the reproduction script, as returned by write_script."},
        "status": {"type": "string", "enum": list(STATUSES)},
        "summary": {"type": "string", "description": "What the script does and what happened."},
        "observed": {"type": "string", "description": "Exact output of your last run that shows the problem."}},
        "required": ["status", "summary"]}}}


def load_prompt():
    text = PROMPT_FILE.read_text(encoding="utf-8")
    import hashlib
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    m = re.search(r"prompt_version:\s*(\S+)", text)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return (m.group(1) if m else "?"), system, user, sha


SECOND_ATTEMPT = """

EARLIER ATTEMPT:
An earlier attempt did not reproduce the problem. Its own report:
<<<
{SUMMARY}
>>>
The issue's setup may differ from this environment (database backend, library version, data, configuration,
the exact sequence of calls). Try variants of the reported scenario that keep the reported behaviour. Report
not_reproduced only if none of them shows it."""


def status_lines(ex) -> List[str]:
    return [l for l in ex.repo_status().splitlines() if l.strip()]


STATUS_LINE = re.compile(r"^\s*[ MADRCU?!]{1,2}\s+(.+)$")


def status_path(line: str) -> str:
    """Path from a `git status --porcelain` line. The executors strip the whole output, so the first line can
    lose its leading space (" M path" -> "M path"); a fixed column (line[3:]) then cuts the path's first letter
    (bug found 2026-12-12)."""
    m = STATUS_LINE.match(line)
    return m.group(1).split(" -> ")[-1].strip().strip('"') if m else ""


def restore_repo(ex, before: List[str]) -> List[str]:
    """Undo only what changed since `before` (git status lines): tracked files checked out, new files removed."""
    now = status_lines(ex)
    new = [l for l in now if l not in set(before)]
    for l in new:
        path = status_path(l)
        if not path:
            continue
        if l.lstrip().startswith("??"):
            ex.run(f"rm -rf -- {shlex.quote(path)}", timeout=60)
        else:
            ex.run(f"git checkout -- {shlex.quote(path)} 2>/dev/null || rm -rf -- {shlex.quote(path)}", timeout=60)
    return new


def run_script(ex, src: str, n: int, timeout: int):
    """Copy a reproduction script to <repro_dir>/reproduce.py and run it n times in fresh processes
    (PYTHONHASHSEED=0, repository first on the import path). Returns (path, runs); each run has exit code,
    marker (last non-empty line if it is BUG_REPRODUCED / BUG_NOT_REPRODUCED, else None) and output tails."""
    target = f"{ex.repro_dir}/reproduce.py"
    ex.write_file(target, src)
    pp = f"PYTHONPATH={shlex.quote(ex.repo_dir)}${{PYTHONPATH:+:$PYTHONPATH}}"
    runs = []
    for _ in range(n):
        r = ex.run(ex.env_prefix + f"cd {shlex.quote(ex.repro_dir)} && PYTHONHASHSEED=0 {pp} "
                   f"timeout {timeout} {ex.python} reproduce.py", timeout=timeout + 30)
        out = r["stdout"] or ""
        lines = [l.strip() for l in out.splitlines() if l.strip()]
        last = lines[-1] if lines else ""
        runs.append({"exit_code": r["exit_code"], "timed_out": r["exit_code"] in (124, None),
                     "marker": last if last in MARKERS else None, "last_line": last[:300],
                     "markers_elsewhere": sum(1 for l in lines[:-1] if l in MARKERS),
                     "stdout_tail": out[-3000:], "stderr_tail": (r["stderr"] or "")[-3000:],
                     "seconds": r.get("seconds")})
    return target, runs


class Reproducer:
    def __init__(self, *, executor, client: Optional[OpenRouterClient], rc: Optional[RoleConfig], cfg: dict,
                 instance: dict, previous_summary: Optional[str] = None):
        self.ex, self.client, self.rc, self.cfg, self.instance = executor, client, rc, cfg, instance
        self.previous_summary = previous_summary      # second attempt: the first attempt's own report only
        self.a, self.c = cfg["agent"], cfg["check"]
        self.t = CodeAnalysisAgent(executor=executor, client=None, rc=None, cfg=cfg["tools"], instance=instance,
                                   reproduction=None, scripts=[], hints=[])
        self.version, self.system, self.template, self.prompt_sha = load_prompt()
        self.before: List[str] = []
        self.contents: dict = {}        # script path -> content last written with write_script
        self.ran: dict = {}             # script path -> content it had when last run (run_python / trace_execution)

    def tools(self, final: bool) -> List[dict]:
        return [FINISH] if final else STRUCTURAL + RUNTIME + [FINISH]

    def first_message(self) -> str:
        groups = ("- Search: " + ", ".join(sorted(STRUCT_NAMES)) + "\n- Run: " + ", ".join(sorted(RUNTIME_NAMES))
                  + "\n- Stop: finish")
        return (self.template.replace("{TOOL_GROUPS}", groups).replace("{REPO_DIR}", self.ex.repo_dir)
                .replace("{TIME_LIMIT}", str(self.a["time_limit_seconds"]))
                .replace("{MAX_TURNS}", str(self.a["max_turns"]))
                .replace("{CHECK_RUNS}", str(self.c["runs"]))
                .replace("{ISSUE}", self.instance["problem_statement"])
                + (SECOND_ATTEMPT.replace("{SUMMARY}", self.previous_summary) if self.previous_summary else ""))

    # ------------------------------------------------------------ check
    def check(self, path: str) -> dict:
        undone = restore_repo(self.ex, self.before)
        src = self.ex.read_file(path) or ""
        target, runs = run_script(self.ex, src, int(self.c["runs"]), int(self.c["timeout_seconds"]))
        undone += restore_repo(self.ex, self.before)          # the script itself must not change the repo
        passed = all(x["exit_code"] == 0 and x["marker"] == "BUG_REPRODUCED" for x in runs)
        consistent = len({(x["exit_code"], x["marker"]) for x in runs}) == 1
        return {"script": path, "copied_to": target, "script_text": src, "runs": runs, "passed": passed,
                "consistent": consistent, "repo_changes_undone": undone[:50]}

    @staticmethod
    def feedback(chk: dict, tries_left: int) -> str:
        lines = [f"Check of {chk['script']} ({len(chk['runs'])} fresh runs on a clean repository): FAILED."]
        for i, r in enumerate(chk["runs"], 1):
            lines.append(f"run {i}: exit code {r['exit_code']}{' (timed out)' if r['timed_out'] else ''}, "
                         f"last line: {r['last_line']!r}")
        r = chk["runs"][0]
        lines.append("run 1 stdout (end):\n" + clip(r["stdout_tail"], 1500))
        lines.append("run 1 stderr (end):\n" + clip(r["stderr_tail"], 1500))
        if not chk["consistent"]:
            lines.append("The runs did not all give the same result: the script is not deterministic.")
        lines.append("It counts as reproduced only if every run exits normally and its last line is "
                     f"BUG_REPRODUCED. Fix the script (write_script), run it, then call finish again. "
                     f"Tries left: {tries_left}.")
        return "\n".join(lines)

    def note_call(self, name: str, args: dict) -> None:
        if name == "write_script":
            nm = str(args.get("name", "")).strip()
            if re.fullmatch(r"[A-Za-z0-9_\-]+\.py", nm):
                self.contents[f"{self.ex.work_dir}/{nm}"] = str(args.get("content", ""))
        elif name in ("run_python", "trace_execution") and args.get("script"):
            p = str(args["script"])
            if p in self.contents:
                self.ran[p] = self.contents[p]

    # ------------------------------------------------------------ loop
    def run(self) -> dict:
        self.before = status_lines(self.ex)
        messages = [{"role": "system", "content": self.system}, {"role": "user", "content": self.first_message()}]
        started = time.time()
        turns_used = no_tool = retries = 0
        turn_limit = self.a["max_turns"]        # raised by retry_extra_turns when a failed check gets a retry
        final, ended_by, report = False, None, None
        checks, turns, llm_errors = [], [], []
        limit, every = self.a["time_limit_seconds"], int(self.a.get("status_every") or 0)
        while ended_by is None:
            left = limit - (time.time() - started)
            if not final and (turns_used >= turn_limit or left <= self.a["final_turn_seconds"]):
                final = True
                messages.append({"role": "user", "content": "The budget for tools is used up. Call finish now "
                                 "with your best script and an honest status."})
            kw = {"tool_choice": {"type": "function", "function": {"name": "finish"}}} if final else {}
            turn = None
            for _ in range(self.a["llm_attempts"]):
                try:
                    turn = self.client.chat_tools(messages, self.tools(final), self.rc, role="reproducer",
                                                  prompt_hash=self.prompt_sha, **kw)
                    break
                except LLMError as e:
                    llm_errors.append(str(e)[:4000])
            if turn is None:
                ended_by = "llm_error"
                break
            messages.append(turn.message)
            names = [c["name"] for c in turn.tool_calls]
            turns.append({"turn": turns_used, "tools": names, "cached": turn.cached, "usage": turn.usage,
                          "served_provider": turn.served_provider, "seconds": turn.seconds,
                          "reasoning_chars": turn.reasoning_chars})
            if not turn.tool_calls:
                if final:
                    ended_by = "no_finish"
                    break
                no_tool += 1
                if no_tool >= self.a["max_no_tool_replies"]:
                    ended_by = "no_tool_calls"
                else:
                    messages.append({"role": "user", "content": "Use a tool, or call finish."})
                continue
            if not final and any(n != "finish" for n in names):
                turns_used += 1
            fin = None
            for call in turn.tool_calls:
                try:
                    args = json.loads(call["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                if not isinstance(args, dict):
                    result = "Error: arguments are not a JSON object."
                elif call["name"] == "finish":
                    fin = args
                    result = "Recorded."
                elif final:
                    result = "Error: only finish is allowed now."
                else:
                    result, _ = self.t.call_tool(call["name"], args)
                    self.note_call(call["name"], args)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if fin is not None:
                report = fin
                status = fin.get("status")
                path = str(fin.get("script") or "")
                if status not in STATUSES:
                    if final:
                        ended_by = "bad_finish"
                    else:
                        messages.append({"role": "user", "content": f"Error: status must be one of {list(STATUSES)}."})
                    continue
                if not path and status == "reproduced" and not final:
                    messages.append({"role": "user", "content": "Error: give the script path (from write_script) "
                                     "in finish."})
                    continue
                if (path and status == "reproduced" and not final and path in self.contents
                        and self.ran.get(path) != self.contents[path]):
                    messages.append({"role": "user", "content": f"Error: {path} has not been run since it was last "
                                     "written. Run it (run_python) and check its output, then call finish."})
                    continue
                if path and path not in self.t.written:
                    if final or status != "reproduced":
                        ended_by = "finish"
                    else:
                        messages.append({"role": "user", "content": "Error: script must be a path returned by "
                                         f"write_script: {self.t.written or '(none written yet)'}."})
                    continue
                if path:
                    chk = self.check(path)
                    chk.update({"attempt": len(checks) + 1, "agent_status": status})
                    checks.append(chk)
                    if (status == "reproduced" and not chk["passed"] and retries < self.a["max_check_retries"]
                            and limit - (time.time() - started) > self.a["final_turn_seconds"]):
                        retries += 1
                        final = False                  # a retry gets its own turns, even after the budget
                        turn_limit = max(turn_limit, turns_used + int(self.a.get("retry_extra_turns", 3)))
                        messages.append({"role": "user", "content": self.feedback(chk, self.a["max_check_retries"] - retries)})
                        continue
                ended_by = "finish"
                continue
            if final:
                ended_by = "no_finish"
                break
            if every and turns_used and turns_used % every == 0 and any(n != "finish" for n in names):
                left = int(limit - (time.time() - started))
                messages.append({"role": "user", "content": f"Status: turn {turns_used} of {self.a['max_turns']}, "
                                 f"about {max(0, left)} seconds left. Scripts written: {self.t.written or '(none)'}."})
        last = checks[-1] if checks else None
        agent_status = (report or {}).get("status")
        if ended_by in ("llm_error", "no_finish", "no_tool_calls", "bad_finish"):
            status = ended_by
        elif agent_status == "reproduced":
            status = "reproduced" if (last and last["passed"]) else ("check_failed" if last else "no_script")
        else:
            status = agent_status or "no_finish"
        undone_end = restore_repo(self.ex, self.before)
        t = self.client.totals if self.client else None
        return {
            "instance_id": self.instance["instance_id"], "status": status, "agent_status": agent_status,
            "ended_by": ended_by, "script": (last or {}).get("script_text"), "script_path": (last or {}).get("script"),
            "summary": (report or {}).get("summary"), "observed": (report or {}).get("observed"),
            "checks": checks, "retries_used": retries, "turns_used": turns_used, "max_turns": self.a["max_turns"],
            "seconds": round(time.time() - started, 1), "time_limit_seconds": limit,
            "repo_changes_undone_at_end": undone_end[:50], "tool_log": self.t.tool_log,
            "raw_traces": {tr["id"]: tr["raw"] for tr in self.t.traces}, "turns": turns,
            "llm_errors": llm_errors, "messages": messages,
            "llm_totals": dict(t.__dict__) if t else None,
            "prompt_version": self.version, "prompt_sha256": self.prompt_sha,
        }
