"""Stage A, Step 2A: reproduction agent (GLM, tool calls, in the Modal sandbox).

The agent sees only the issue (no hypotheses, no patches). It may run shell
commands in /testbed and write scripts under /tmp/repro/, then calls finish
with a status. Time limit (config) runs from when the sandbox is ready and
includes LLM time. Afterwards the repo is put back exactly as it was (tracked
edits reverted, new untracked files removed) and that is checked.

Standalone (starts its own sandbox, cleans git history first, then terminates):
    python experiment-3/stage_a/reproduce_issue.py --ids django__django-14434
The Stage A runner instead calls run_reproduction() on a shared sandbox.

Writes outputs/stage_a/<id>/reproduction.json and reproduction_transcript.json.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import posixpath
import re
import time

from common import PROMPTS, batch_ids, instance_dir, load_config, read_json, write_json

PROMPT_FILE = PROMPTS / "reproduce_issue.md"
STATUSES = ("reproduced", "not_reproduced", "environment_failure", "inconclusive")
SCRATCH = "/tmp/repro/"

TOOLS = [
    {"type": "function", "function": {
        "name": "run",
        "description": "Run a bash command in /testbed (environment active). Returns exit code, stdout, stderr.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                       "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Write a file under /tmp/repro/ (for example a reproduction script).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"},
                                                       "content": {"type": "string"}},
                       "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "finish",
        "description": "Report the reproduction result and stop.",
        "parameters": {"type": "object", "properties": {
            "status": {"type": "string", "enum": list(STATUSES)},
            "summary": {"type": "string", "description": "What you ran and what happened."},
            "reproduction_commands": {"type": "array", "items": {"type": "integer"},
                                      "description": "Indexes of the commands that reproduce (or try to reproduce) the problem."},
            "observations": {"type": "array", "items": {"type": "object", "properties": {
                "command_index": {"type": "integer"},
                "excerpt": {"type": "string", "description": "Exact text from that command's output."}},
                "required": ["command_index", "excerpt"]}}},
            "required": ["status", "summary", "observations"]}}},
]


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n... [{len(text) - limit} characters omitted] ...\n{text[-half:]}"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


VERIFY_RULE = "lines-in-order-v2"


def excerpt_in_output(excerpt: str, output: str) -> bool:
    """Every non-empty line of the excerpt appears in the output, in the same
    order (lines may be skipped in between); each line is matched within one
    output line, whitespace-normalised. Invented or edited text fails."""
    want = [_norm(l) for l in excerpt.splitlines() if _norm(l)]
    have = [_norm(l) for l in output.splitlines()]
    if not want:
        return False
    i = 0
    for line in have:
        if i < len(want) and want[i] in line:
            i += 1
    return i == len(want)


def verify_observations(observations: list, commands: list[dict]) -> list[dict]:
    out = []
    for obs in observations or []:
        idx = obs.get("command_index") if isinstance(obs, dict) else None
        excerpt = obs.get("excerpt", "") if isinstance(obs, dict) else ""
        ok = (isinstance(idx, int) and 1 <= idx <= len(commands)
              and excerpt_in_output(excerpt, commands[idx - 1]["stdout"] + "\n" + commands[idx - 1]["stderr"]))
        out.append({"command_index": idx, "excerpt": excerpt, "verified": ok})
    return out


def snapshot_status(sb) -> list[str]:
    return sorted(sb.run("git status --porcelain=v1 --untracked-files=all")["stdout"].splitlines())


def restore_repo(sb, before: list[str]) -> dict:
    """Revert tracked edits and remove untracked files the agent created."""
    after = snapshot_status(sb)
    changed = sorted(set(after) - set(before))
    new_untracked = [l[3:] for l in changed if l.startswith("?? ")]
    sb.run("git checkout -- .")
    for path in new_untracked:
        sb.run(f"rm -rf -- {json.dumps(path)}")
    final = snapshot_status(sb)
    return {"changed_by_agent": changed, "restored": final == before}


def run_reproduction(sb, instance: dict, cfg: dict, sandbox_cfg: dict, llm_chat=None) -> tuple[dict, list]:
    """Run the agent on a ready sandbox. Returns (report, transcript)."""
    if llm_chat is None:
        from llm import chat_tools as llm_chat
    version, system, template = load_prompt()
    limit = cfg["time_limit_seconds"]
    user = template.replace("{TIME_LIMIT_SECONDS}", str(limit)).replace(
        "{ISSUE}", instance["problem_statement"])
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    prefix = f"{sandbox_cfg['env_setup']}; cd {sandbox_cfg['repo_dir']}; "
    before = snapshot_status(sb)
    commands, turns, api_errors, finish = [], [], [], None
    no_tool, ended_by, sent = 0, None, None
    last_cmd, repeats, nudges, final_turn = None, 0, 0, False
    started = time.time()

    while ended_by is None:
        remaining = limit - (time.time() - started)
        if final_turn:  # the last turn has been used without finish
            ended_by = "time_limit"
            break
        tools = TOOLS
        if remaining <= cfg["final_turn_seconds"]:
            final_turn = True
            tools = [t for t in TOOLS if t["function"]["name"] == "finish"]
            messages.append({"role": "user", "content": (
                f"About {max(0, int(remaining))} seconds are left. Call finish now with the status and "
                "the observations you have (exact excerpts from command outputs).")})
        try:
            turn = llm_chat(messages, tools, model=cfg["model"], reasoning=cfg["reasoning"],
                            max_tokens=cfg["max_tokens"], timeout=max(remaining, 15))
        except Exception as exc:  # API error or timeout
            api_errors.append(f"{type(exc).__name__}: {str(exc)[:300]}")
            if len(api_errors) >= cfg["max_attempts"]:
                ended_by = "llm_errors"
            continue
        sent = sent or turn.params
        turns.append({"seconds": turn.seconds, "finish_reason": turn.finish_reason,
                      "usage": turn.usage, "tool_calls": [c["name"] for c in turn.tool_calls]})
        messages.append(turn.message)
        if not turn.tool_calls:
            no_tool += 1
            if no_tool >= cfg["max_no_tool_replies"]:
                ended_by = "no_tool_calls"
            else:
                messages.append({"role": "user", "content": "Use a tool, or call finish."})
            continue
        for call in turn.tool_calls:
            try:
                args = json.loads(call["arguments"] or "{}")
            except json.JSONDecodeError:
                args = None
            if not isinstance(args, dict):
                result = "Error: arguments are not a JSON object."
            elif call["name"] == "finish":
                finish = args
                ended_by = "finish"
                result = "Recorded."
            elif call["name"] == "run":
                left = limit - (time.time() - started)
                timeout = int(max(1, min(cfg["command_timeout_seconds"], left)))
                cmd = str(args.get("command", ""))
                try:
                    res = sb.run(prefix + cmd, timeout=timeout)
                except Exception as exc:
                    res = {"exit_code": None, "stdout": "", "stderr": f"[sandbox error: {exc}]",
                           "seconds": None}
                commands.append({"index": len(commands) + 1, "command": cmd,
                                 "exit_code": res["exit_code"], "seconds": res["seconds"],
                                 "stdout": res["stdout"][-50000:], "stderr": res["stderr"][-50000:]})
                result = (f"[command {len(commands)}] exit code {res['exit_code']}\n"
                          f"STDOUT:\n{clip(res['stdout'], cfg['output_chars_to_model'])}\n"
                          f"STDERR:\n{clip(res['stderr'], cfg['output_chars_to_model'])}")
                repeats = repeats + 1 if cmd == last_cmd else 1
                last_cmd = cmd
                if repeats >= cfg["repeat_nudge_after"]:
                    nudges += 1
                    result += (f"\n\nNote: you have run this exact command {repeats} times in a row. "
                               "If you have what you need, call finish.")
            elif call["name"] == "write_file":
                path = posixpath.normpath(str(args.get("path", "")))
                if not path.startswith(SCRATCH):
                    result = f"Error: files may only be written under {SCRATCH}"
                else:
                    data = base64.b64encode(str(args.get("content", "")).encode()).decode()
                    res = sb.run(f"mkdir -p {json.dumps(posixpath.dirname(path))} && "
                                 f"echo {data} | base64 -d > {json.dumps(path)}")
                    result = "Written." if res["exit_code"] == 0 else f"Error: {res['stderr'][:500]}"
            else:
                result = f"Error: unknown tool {call['name']!r}"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if ended_by == "finish":
                break

    seconds = round(time.time() - started, 1)
    restore = restore_repo(sb, before)
    status = (finish or {}).get("status")
    status_note = None
    if status not in STATUSES:
        status_note = f"no valid status from agent ({status!r}); ended by {ended_by}"
        status = "inconclusive"
    report = {
        "instance_id": instance["instance_id"],
        "step": "A2A_reproduction",
        "status": status,
        "status_note": status_note,
        "ended_by": ended_by,
        "model": cfg["model"],
        "reasoning": cfg["reasoning"],
        "sent_params": sent,
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest(),
        "time_limit_seconds": limit,
        "seconds_used": seconds,
        "llm_turns": len(turns),
        "repeat_nudges": nudges,
        "final_turn_used": final_turn,
        "llm_errors": api_errors,
        "summary": (finish or {}).get("summary"),
        "reproduction_commands": (finish or {}).get("reproduction_commands"),
        "observation_check": VERIFY_RULE,
        "observations": verify_observations((finish or {}).get("observations"), commands),
        "commands": [{k: (clip(v, 4000) if k in ("stdout", "stderr") else v) for k, v in c.items()}
                     for c in commands],
        "repo_changes_by_agent": restore["changed_by_agent"],
        "repo_restored": restore["restored"],
        # LLM calls failed (e.g. no API key): not a reproduction result; rerun this instance
        "pipeline_failure": ended_by == "llm_errors",
    }
    transcript = {"turns": turns, "messages": messages, "commands_full": commands}
    return report, transcript


def main() -> None:
    from sandbox import InstanceSandbox, head_changes, history_is_clean, mode_only_changes

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    top = load_config()
    cfg = dict(top["reproduction"], max_tokens=top["max_tokens"], max_attempts=top["max_attempts"])
    sandbox_cfg = top["sandbox"]
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        inst = read_json(instance_dir(iid) / "instance.json")
        try:
            with InstanceSandbox(iid, sandbox_cfg) as sb:
                sb.clean_git_history()
                hb = sb.compare_to_base(inst["base_commit"])
                problems = history_is_clean(sb.git_state(), inst["base_commit"], hb,
                                            sandbox_cfg.get("allowed_head_changes", ()))
                if problems:
                    print(f"{iid}: git history not clean, agent not started: {problems}")
                    continue
                report, transcript = run_reproduction(sb, inst, cfg, sandbox_cfg)
        except Exception as exc:  # sandbox start or runtime failure: record, go on
            write_json(instance_dir(iid) / "reproduction_error.json",
                       {"instance_id": iid, "error": f"{type(exc).__name__}: {exc}"})
            print(f"{iid}: ERROR {type(exc).__name__}: {str(exc)[:200]}")
            continue
        report["sandbox_start_seconds"] = sb.start_seconds
        report["image_head_changes"] = {"files": head_changes(hb), "mode_only_changes": mode_only_changes(hb),
                                       "diff": hb.get("diff_base_to_head")} \
            if head_changes(hb) or mode_only_changes(hb) else None
        write_json(instance_dir(iid) / "reproduction.json", report)
        write_json(instance_dir(iid) / "reproduction_transcript.json", transcript)
        verified = sum(o["verified"] for o in report["observations"])
        if report["pipeline_failure"]:
            print(f"{iid}: PIPELINE FAILURE (LLM calls failed: {report['llm_errors'][-1][:150]}); rerun")
            continue
        print(f"{iid}: {report['status']} (ended by {report['ended_by']}, "
              f"{report['seconds_used']}s, {len(report['commands'])} commands, "
              f"observations verified {verified}/{len(report['observations'])}, "
              f"repo restored {report['repo_restored']})")


if __name__ == "__main__":
    main()
