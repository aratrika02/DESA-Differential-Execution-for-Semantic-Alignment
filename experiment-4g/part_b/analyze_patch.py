"""Experiment 4, Part B, step 1: AutoCodeRover-style patch-analysis agent (GLM 5.3, Modal sandbox).

The candidate patch (Experiment 3's cleaned diff, scratch files removed) is applied in /testbed; the
agent sees ONLY the patch (no issue, no spec, no tests, no labels) and searches the patched repo with
Experiment 3's search tools (experiment-3/stage_a/sandbox_tools/acr_tool.py). Each LLM turn is one
round; after the last round only add_evidence and finish are allowed. add_evidence copies the exact
lines from the patched file. finish carries the agent's own behavior report, which is saved but
hidden from later steps (kept for comparison only).

    python experiment-4g/part_b/analyze_patch.py --batch 00 --dry-run
    python experiment-4g/part_b/analyze_patch.py --batch 00
Writes experiment-4g/outputs/part_b/<id>/patch_evidence.json and patch_analysis_transcript.json.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
EXP3 = ROOT / "experiment-3"
OUT = EXP / "outputs" / "part_b"
PROMPT_FILE = EXP / "prompts" / "analyze_patch.md"
STEP = "B1_patch_analysis"
for p in (ROOT, EXP3 / "stage_a"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from retrieve_context import (AGENT_TYPES, SEARCH_NAMES, SEARCH_TOOLS, TOOL_FILE,  # noqa: E402
                              _fn, clip, is_duplicate)

ROLES = ("changed_code", "caller", "dependency", "related")
EVIDENCE_TOOLS = [
    {"type": "function", "function": {
        "name": "add_evidence",
        "description": "Record a piece of evidence: the exact lines are copied from the patched file.",
        "parameters": {"type": "object", "properties": {
            "file": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"},
            "type": {"type": "string", "enum": list(AGENT_TYPES)},
            "role": {"type": "string", "enum": list(ROLES)},
            "relevance": {"type": "string"}},
            "required": ["file", "start_line", "end_line", "type", "role", "relevance"]}}},
    _fn("finish", "Stop and give your report on the observable behavior of the patched code.",
        {"report": "string"}, ["report"]),
]
TOOLS = SEARCH_TOOLS + EVIDENCE_TOOLS


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def batch_ids(batch: str) -> list[str]:
    name = batch if batch.startswith("batch_") else f"batch_{batch}"
    return (EXP / "exp_population" / "batches" / f"{name}.txt").read_text().split()


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def build_user(template: str, diff: str, cfg: dict) -> str:
    return (template.replace("{MAX_ITERATIONS}", str(cfg["max_iterations"]))
            .replace("{MAX_EVIDENCE_LINES}", str(cfg["max_evidence_lines"]))
            .replace("{PATCH}", diff))


def apply_patch(sb, diff: str, apply_method: str, repo: str) -> dict:
    data = base64.b64encode(diff.encode()).decode()
    sb.run(f"echo {data} | base64 -d > /tmp/candidate.diff")
    flags = "--recount" if "recount" in (apply_method or "") else ""
    chk = sb.run(f"cd {repo} && git apply --check {flags} /tmp/candidate.diff")
    if chk["exit_code"] != 0:
        return {"applied": False, "error": (chk["stdout"] + chk["stderr"])[-1000:]}
    res = sb.run(f"cd {repo} && git apply {flags} /tmp/candidate.diff")
    if res["exit_code"] != 0:
        return {"applied": False, "error": (res["stdout"] + res["stderr"])[-1000:]}
    return {"applied": True, "flags": flags, "state": repo_state(sb, repo)}


def repo_state(sb, repo: str) -> str:
    """Hash of the working tree changes (to check the agent changed nothing)."""
    out = sb.run(f"cd {repo} && git status --porcelain=v1 --untracked-files=all && git diff")["stdout"]
    return hashlib.sha256(out.encode()).hexdigest()


def run_analysis(sb, iid: str, diff: str, applied: dict, cfg: dict, sandbox_cfg: dict,
                 llm_chat=None, python_bin: str | None = None) -> tuple[dict, dict]:
    if llm_chat is None:
        from llm import chat_tools as llm_chat
    version, system, template = load_prompt()
    user = build_user(template, diff, cfg)
    repo = sandbox_cfg["repo_dir"]
    py = python_bin or "$(ls /opt/miniconda3/bin/python3 2>/dev/null || command -v python3)"
    env = f"ACR_ROOT={repo} ACR_SHOW_LIMIT={cfg['show_limit']} ACR_MAX_LINES={cfg['max_lines_per_result']}"
    data = base64.b64encode(TOOL_FILE.read_bytes()).decode()
    sb.run(f"mkdir -p /tmp/acr && echo {data} | base64 -d > /tmp/acr/acr_tool.py")
    build = sb.run(f"{env} {py} /tmp/acr/acr_tool.py build", timeout=600)   # index of the PATCHED repo

    def tool(name, args):
        b64 = base64.b64encode(json.dumps(args).encode()).decode()
        res = sb.run(f"{env} {py} /tmp/acr/acr_tool.py {name} {b64}", timeout=120)
        return (res["stdout"] + (("\n" + res["stderr"]) if res["exit_code"] else "")).strip()

    evidence: list[dict] = []
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    api_calls, rejected, duplicates, llm_errors, turns = [], [], [], [], []
    rounds, wrapup, no_tool, ended_by, sent, report_text = 0, 0, 0, None, None, None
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
                messages.append({"role": "user", "content": "Use a tool, or call finish with your report."})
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
                                "relevance": str(args.get("relevance", "")), "source": "patch_analysis_agent",
                                "round": rounds}
                        dup = is_duplicate(item, evidence)
                        if dup:
                            duplicates.append({**item, "duplicate_of": dup})
                            result = f"Not added: duplicate of {dup}."
                        elif cfg.get("max_evidence_items") and len(evidence) >= cfg["max_evidence_items"]:
                            result = "Not added: evidence limit reached."
                        else:
                            item["evidence_id"] = f"P{len(evidence) + 1}"
                            evidence.append(item)
                            result = f"Added as {item['evidence_id']} ({got['file']}:{s}-{e})."
                if result.startswith("Error"):
                    rejected.append({"args": args, "reason": result})
            elif name == "finish":
                text = str(args.get("report") or "").strip()
                if text:
                    ended_by, report_text, result = "finish", text, "Recorded."
                else:
                    result = "Error: finish needs a report on the observable behavior of the patched code."
            else:
                result = f"Error: unknown tool {name!r}."
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        if ended_by is None and searching and rounds >= cfg["max_iterations"]:
            messages.append({"role": "user", "content": "That was the last search round. Record any remaining "
                                                        "evidence with add_evidence, then call finish with your report."})
        if ended_by is None and not searching and wrapup >= cfg["wrapup_turns"]:
            ended_by = "wrapup_limit"

    report = {
        "instance_id": iid,
        "step": STEP,
        "model": cfg["model"],
        "reasoning": cfg["reasoning"],
        "sent_params": sent,
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest(),
        "saw": "candidate patch only",
        "patch_apply_flags": applied.get("flags"),
        "max_iterations": cfg["max_iterations"],
        "rounds_used": rounds,
        "ended_by": ended_by,
        "seconds": round(time.time() - started, 1),
        "llm_errors": llm_errors,
        "index_build": (build["stdout"] + build["stderr"]).strip()[-500:],
        "api_calls": api_calls,
        "M": len(evidence),
        "evidence": evidence,
        "duplicates_dropped": duplicates,
        "rejected_evidence": rejected,
        # the agent's own behavior report: kept for comparison, NOT passed to later steps
        "agent_report_hidden": report_text,
        "repo_changed_by_agent": repo_state(sb, sandbox_cfg["repo_dir"]) != applied.get("state"),
        "pipeline_failure": ended_by == "llm_errors",
    }
    return report, {"turns": turns, "messages": messages}


def main() -> None:
    from sandbox import InstanceSandbox, head_changes, history_is_clean, mode_only_changes

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--dry-run", action="store_true", help="print the prompt, no sandbox, no LLM call")
    args = parser.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["patch_analysis"], max_tokens=top["max_tokens"], max_attempts=top["max_attempts"])
    version, system, template = load_prompt()
    file_sha = hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()
    if cfg.get("frozen_prompt_sha256") and (file_sha != cfg["frozen_prompt_sha256"]
                                            or version != cfg.get("frozen_prompt_version")):
        raise SystemExit(f"prompt file is not the frozen {cfg.get('frozen_prompt_version')}; not running")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        inst = read_json(ROOT / "experiment-3b" / "outputs" / "stage_a" / iid / "instance.json")
        pc = read_json(ROOT / top["patch_source"].format(instance_id=iid))
        if pc.get("apply_status") not in ("applied", "gold"):   # 4g: gold patches carry apply_status "gold"; applying is checked in the sandbox below
            print(f"{iid}: patch not marked applicable ({pc.get('apply_status')}); skipped")
            continue
        if args.dry_run:
            print(f"===== {iid} =====\n[SYSTEM]\n{system}\n\n[USER]\n{build_user(template, pc['diff'], cfg)}\n")
            continue
        d = OUT / iid
        try:
            with InstanceSandbox(iid, top["sandbox"]) as sb:
                sb.clean_git_history()
                hb = sb.compare_to_base(inst["base_commit"])
                problems = history_is_clean(sb.git_state(), inst["base_commit"], hb,
                                            top["sandbox"].get("allowed_head_changes", ()))
                if problems:
                    print(f"{iid}: git history not clean, agent not started: {problems}")
                    continue
                applied = apply_patch(sb, pc["diff"], pc.get("apply_method"), top["sandbox"]["repo_dir"])
                if not applied["applied"]:
                    write_json(d / "patch_analysis_error.json", {"instance_id": iid, "error": "patch did not apply",
                                                                "detail": applied["error"]})
                    print(f"{iid}: patch did not apply in the sandbox: {applied['error'][:200]}")
                    continue
                report, transcript = run_analysis(sb, iid, pc["diff"], applied, cfg, top["sandbox"])
        except Exception as exc:
            write_json(d / "patch_analysis_error.json", {"instance_id": iid, "error": f"{type(exc).__name__}: {exc}"})
            print(f"{iid}: ERROR {type(exc).__name__}: {str(exc)[:200]}")
            continue
        report["image_head_changes"] = {"files": head_changes(hb), "mode_only_changes": mode_only_changes(hb)} \
            if head_changes(hb) or mode_only_changes(hb) else None
        write_json(d / "patch_evidence.json", report)
        write_json(d / "patch_analysis_transcript.json", transcript)
        if report["pipeline_failure"]:
            print(f"{iid}: PIPELINE FAILURE (LLM calls failed: {report['llm_errors'][-1][:150]}); rerun")
            continue
        roles = [e["role"] for e in report["evidence"]]
        print(f"{iid}: M={report['M']} ({', '.join(f'{r} {roles.count(r)}' for r in ROLES)}), rounds "
              f"{report['rounds_used']}/{report['max_iterations']}, ended by {report['ended_by']}, "
              f"{report['seconds']}s, report {'yes' if report['agent_report_hidden'] else 'NO'}, "
              f"repo changed {report['repo_changed_by_agent']}")


if __name__ == "__main__":
    main()
