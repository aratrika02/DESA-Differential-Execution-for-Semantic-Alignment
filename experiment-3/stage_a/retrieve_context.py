"""Stage A, Step 2B: AutoCodeRover-style iterative retrieval agent (GLM, sandbox).

Inputs: the issue and the reproduction report (no hypotheses, no patches).
The agent works in rounds (AutoCodeRover "strata"): each LLM turn is one round
and may call several search APIs (stage_a/sandbox_tools/acr_tool.py, run inside
the sandbox). After the last round, only add_evidence and finish are allowed.
Evidence: the agent gives file + line range; the script copies the exact lines
from the file. Verified reproduction observations are added automatically as
diagnostic execution_log evidence. Duplicates (same file and range, or same
content) are dropped. Read-only: nothing under /testbed is written.

Standalone (own sandbox; needs reproduction.json from Step 2A):
    python experiment-3/stage_a/retrieve_context.py --ids django__django-14434
Writes outputs/stage_a/<id>/retrieved_evidence.json and retrieval_transcript.json.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import time
from pathlib import Path

from common import PROMPTS, batch_ids, instance_dir, load_config, read_json, write_json

PROMPT_FILE = PROMPTS / "retrieve_context.md"
TOOL_FILE = Path(__file__).resolve().parent / "sandbox_tools" / "acr_tool.py"
AGENT_TYPES = ("source", "docstring", "test", "documentation")
ROLES = ("diagnostic", "specification")


def _fn(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": t} for k, t in props.items()}, "required": required}}}


SEARCH_TOOLS = [
    _fn("search_class", "Class signature (header and method def lines) of every class with this name.",
        {"cls": "string"}, ["cls"]),
    _fn("search_class_in_file", "Class signature of the class with this name in the given file.",
        {"cls": "string", "file": "string"}, ["cls", "file"]),
    _fn("search_method", "Full code of every method or function with this name.", {"m": "string"}, ["m"]),
    _fn("search_method_in_class", "Full code of the method with this name in the given class.",
        {"m": "string", "cls": "string"}, ["m", "cls"]),
    _fn("search_method_in_file", "Full code of methods or functions with this name in the given file.",
        {"m": "string", "file": "string"}, ["m", "file"]),
    _fn("search_code", "Python lines containing this exact text, with 3 lines of context.", {"c": "string"}, ["c"]),
    _fn("search_code_in_file", "Lines containing this exact text in the given file, with 3 lines of context.",
        {"c": "string", "file": "string"}, ["c", "file"]),
    _fn("search_docs", "Documentation lines (.rst/.txt/.md) containing this exact text, with 3 lines of context.",
        {"text": "string"}, ["text"]),
    _fn("get_code_around_line", "Numbered lines around a line of a file.",
        {"file": "string", "line": "integer", "window": "integer"}, ["file", "line"]),
]
SEARCH_NAMES = {t["function"]["name"] for t in SEARCH_TOOLS}
EVIDENCE_TOOLS = [
    {"type": "function", "function": {
        "name": "add_evidence",
        "description": "Record a piece of evidence: the exact lines are copied from the file.",
        "parameters": {"type": "object", "properties": {
            "file": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"},
            "type": {"type": "string", "enum": list(AGENT_TYPES)},
            "role": {"type": "string", "enum": list(ROLES)},
            "relevance": {"type": "string"}},
            "required": ["file", "start_line", "end_line", "type", "role", "relevance"]}}},
    _fn("finish", "Stop retrieval. Optionally say what is still missing.", {"note": "string"}, []),
]
TOOLS = SEARCH_TOOLS + EVIDENCE_TOOLS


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
    return re.sub(r"\s+", " ", text or "").strip()


def reproduction_text(rep: dict | None) -> str:
    if not rep:
        return "No reproduction report available."
    lines = [f"Status: {rep.get('status')}", f"Summary: {rep.get('summary') or '(none)'}"]
    cmds = {c["index"]: c for c in rep.get("commands", [])}
    for o in rep.get("observations", []):
        if o.get("verified"):
            cmd = cmds.get(o["command_index"], {}).get("command", "?")
            lines.append(f"Observation (command: {cmd}):\n{o['excerpt']}")
    return "\n".join(lines)


def reproduction_evidence(rep: dict | None) -> list[dict]:
    """Verified reproduction observations as diagnostic execution_log evidence."""
    if not rep:
        return []
    cmds = {c["index"]: c for c in rep.get("commands", [])}
    out = []
    for o in rep.get("observations", []):
        if not o.get("verified"):
            continue
        c = cmds.get(o["command_index"], {})
        out.append({"type": "execution_log", "role": "diagnostic", "file_path": None,
                    "start_line": None, "end_line": None, "content": o["excerpt"],
                    "command": c.get("command"), "command_index": o["command_index"],
                    "exit_code": c.get("exit_code"), "log_ref": "reproduction.json",
                    "relevance": "Observed output of the reproduction run.",
                    "source": "reproduction", "round": 0})
    return out


def is_duplicate(item: dict, kept: list[dict]) -> str | None:
    for k in kept:
        if item.get("file_path") and (k.get("file_path"), k.get("start_line"), k.get("end_line")) == \
                (item["file_path"], item["start_line"], item["end_line"]):
            return k["evidence_id"]
        if _norm(k["content"]) == _norm(item["content"]):
            return k["evidence_id"]
    return None


def run_retrieval(sb, instance: dict, reproduction: dict | None, cfg: dict, sandbox_cfg: dict,
                  llm_chat=None, python_bin: str | None = None) -> tuple[dict, dict]:
    if llm_chat is None:
        from llm import chat_tools as llm_chat
    version, system, template = load_prompt()
    user = (template.replace("{MAX_ITERATIONS}", str(cfg["max_iterations"]))
            .replace("{MAX_EVIDENCE_LINES}", str(cfg["max_evidence_lines"]))
            .replace("{ISSUE}", instance["problem_statement"])
            .replace("{REPRODUCTION}", reproduction_text(reproduction)))
    py = python_bin or "$(ls /opt/miniconda3/bin/python3 2>/dev/null || command -v python3)"
    env = (f"ACR_ROOT={sandbox_cfg['repo_dir']} ACR_SHOW_LIMIT={cfg['show_limit']} "
           f"ACR_MAX_LINES={cfg['max_lines_per_result']}")
    data = base64.b64encode(TOOL_FILE.read_bytes()).decode()
    sb.run(f"mkdir -p /tmp/acr && echo {data} | base64 -d > /tmp/acr/acr_tool.py")
    build = sb.run(f"{env} {py} /tmp/acr/acr_tool.py build", timeout=600)

    def tool(name, args):
        b64 = base64.b64encode(json.dumps(args).encode()).decode()
        res = sb.run(f"{env} {py} /tmp/acr/acr_tool.py {name} {b64}", timeout=120)
        return (res["stdout"] + (("\n" + res["stderr"]) if res["exit_code"] else "")).strip()

    evidence = reproduction_evidence(reproduction)
    for i, e in enumerate(evidence, 1):
        e["evidence_id"] = f"E{i}"
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    api_calls, rejected, duplicates, llm_errors, turns = [], [], [], [], []
    rounds, wrapup, no_tool, ended_by, sent, note = 0, 0, 0, None, None, None
    started = time.time()

    while ended_by is None:
        searching = rounds < cfg["max_iterations"]
        try:
            turn = llm_chat(messages, TOOLS if searching else EVIDENCE_TOOLS, model=cfg["model"],
                            reasoning=cfg["reasoning"], max_tokens=cfg["max_tokens"], timeout=300)
        except Exception as exc:
            llm_errors.append(f"{type(exc).__name__}: {str(exc)[:300]}")
            if len(llm_errors) >= cfg["max_attempts"]:
                ended_by = "llm_errors"
            continue
        sent = sent or turn.params
        messages.append(turn.message)
        names = [c["name"] for c in turn.tool_calls]
        turns.append({"seconds": turn.seconds, "usage": turn.usage, "tool_calls": names})
        if not turn.tool_calls:
            no_tool += 1
            if no_tool >= cfg["max_no_tool_replies"]:
                ended_by = "no_tool_calls"
            else:
                messages.append({"role": "user", "content": "Use a tool, or call finish."})
            continue
        if searching and any(n in SEARCH_NAMES for n in names):
            rounds += 1
        elif not searching:
            wrapup += 1
        for call in turn.tool_calls:
            try:
                args = json.loads(call["arguments"] or "{}")
            except json.JSONDecodeError:
                args = None
            name = call["name"]
            if not isinstance(args, dict):
                result = "Error: arguments are not a JSON object."
            elif name in SEARCH_NAMES:
                if not searching:
                    result = "Error: search rounds are used up. Record evidence with add_evidence, then finish."
                else:
                    out = tool(name, args)
                    api_calls.append({"round": rounds, "api": name, "args": args, "chars": len(out)})
                    result = clip(out, cfg["output_chars_to_model"])
            elif name == "add_evidence":
                result = None
                try:
                    s, e = int(args["start_line"]), int(args["end_line"])
                except (KeyError, TypeError, ValueError):
                    result = "Error: start_line and end_line must be integers."
                if result is None and args.get("type") not in AGENT_TYPES:
                    result = f"Error: type must be one of {AGENT_TYPES}."
                if result is None and args.get("role") not in ROLES:
                    result = f"Error: role must be one of {ROLES}."
                if result is None and e - s + 1 > cfg["max_evidence_lines"]:
                    result = f"Error: at most {cfg['max_evidence_lines']} lines per item; narrow the range."
                if result is None:
                    raw = tool("read_lines", {"file": str(args.get("file", "")), "start": s, "end": e})
                    try:
                        got = json.loads(raw)
                    except json.JSONDecodeError:
                        got = {"error": raw[:300] or "could not read lines"}
                    if "error" in got:
                        result = f"Error: {got['error']}"
                    else:
                        item = {"type": args["type"], "role": args["role"], "file_path": got["file"],
                                "start_line": s, "end_line": e, "content": got["content"],
                                "relevance": str(args.get("relevance", "")), "source": "retrieval_agent",
                                "round": rounds}
                        dup = is_duplicate(item, evidence)
                        if dup:
                            duplicates.append({**item, "duplicate_of": dup})
                            result = f"Not added: duplicate of {dup}."
                        elif cfg.get("max_evidence_items") and sum(
                                x["source"] == "retrieval_agent" for x in evidence) >= cfg["max_evidence_items"]:
                            result = "Not added: evidence limit reached."
                        else:
                            item["evidence_id"] = f"E{len(evidence) + 1}"
                            evidence.append(item)
                            result = f"Added as {item['evidence_id']} ({got['file']}:{s}-{e})."
                if result.startswith("Error"):
                    rejected.append({"args": args, "reason": result})
            elif name == "finish":
                ended_by = "finish"
                note = args.get("note")
                result = "Recorded."
            else:
                result = f"Error: unknown tool {name!r}."
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        if ended_by is None and searching and rounds >= cfg["max_iterations"]:
            messages.append({"role": "user", "content": "That was the last search round. Record any remaining "
                                                        "evidence with add_evidence, then call finish."})
        if ended_by is None and not searching and wrapup >= cfg["wrapup_turns"]:
            ended_by = "wrapup_limit"

    changed = sb.run("git status --porcelain=v1 --untracked-files=all")["stdout"].strip()
    report = {
        "instance_id": instance["instance_id"],
        "step": "A2B_retrieval",
        "model": cfg["model"],
        "reasoning": cfg["reasoning"],
        "sent_params": sent,
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest(),
        "saw_reproduction": reproduction is not None,
        "max_iterations": cfg["max_iterations"],
        "rounds_used": rounds,
        "ended_by": ended_by,
        "finish_note": note,
        "seconds": round(time.time() - started, 1),
        "llm_errors": llm_errors,
        "index_build": (build["stdout"] + build["stderr"]).strip()[-500:],
        "api_calls": api_calls,
        "M": len(evidence),
        "evidence": evidence,
        "duplicates_dropped": duplicates,
        "rejected_evidence": rejected,
        "repo_changed": bool(changed),
        # LLM calls failed (e.g. no API key): not a retrieval result; rerun this instance
        "pipeline_failure": ended_by == "llm_errors",
    }
    return report, {"turns": turns, "messages": messages}


def main() -> None:
    from sandbox import InstanceSandbox, head_changes, history_is_clean, mode_only_changes

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    top = load_config()
    cfg = dict(top["retrieval"], max_tokens=top["max_tokens"], max_attempts=top["max_attempts"])
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        d = instance_dir(iid)
        inst = read_json(d / "instance.json")
        rep_path = d / "reproduction.json"
        if not rep_path.exists():
            print(f"{iid}: no reproduction.json; run reproduce_issue.py first")
            continue
        if read_json(rep_path).get("pipeline_failure"):
            print(f"{iid}: reproduction was a pipeline failure; rerun reproduce_issue.py first")
            continue
        try:
            with InstanceSandbox(iid, top["sandbox"]) as sb:
                sb.clean_git_history()
                hb = sb.compare_to_base(inst["base_commit"])
                problems = history_is_clean(sb.git_state(), inst["base_commit"], hb,
                                            top["sandbox"].get("allowed_head_changes", ()))
                if problems:
                    print(f"{iid}: git history not clean, agent not started: {problems}")
                    continue
                report, transcript = run_retrieval(sb, inst, read_json(rep_path), cfg, top["sandbox"])
        except Exception as exc:  # sandbox start or runtime failure: record, go on
            write_json(d / "retrieval_error.json",
                       {"instance_id": iid, "error": f"{type(exc).__name__}: {exc}"})
            print(f"{iid}: ERROR {type(exc).__name__}: {str(exc)[:200]}")
            continue
        report["image_head_changes"] = {"files": head_changes(hb), "mode_only_changes": mode_only_changes(hb),
                                       "diff": hb.get("diff_base_to_head")} \
            if head_changes(hb) or mode_only_changes(hb) else None
        write_json(d / "retrieved_evidence.json", report)
        write_json(d / "retrieval_transcript.json", transcript)
        if report["pipeline_failure"]:
            print(f"{iid}: PIPELINE FAILURE (LLM calls failed: {report['llm_errors'][-1][:150]}); rerun")
            continue
        roles = [e["role"] for e in report["evidence"]]
        print(f"{iid}: M={report['M']} (diagnostic {roles.count('diagnostic')}, specification "
              f"{roles.count('specification')}), rounds {report['rounds_used']}/{report['max_iterations']}, "
              f"ended by {report['ended_by']}, {report['seconds']}s, duplicates dropped "
              f"{len(report['duplicates_dropped'])}, repo changed {report['repo_changed']}")


if __name__ == "__main__":
    main()
