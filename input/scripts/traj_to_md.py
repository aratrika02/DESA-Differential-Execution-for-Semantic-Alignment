#!/usr/bin/env python3
"""Turn an OpenHands trajectory.json into a readable Markdown file.

Usage:
    python3 input/scripts/traj_to_md.py <instance_folder> [<instance_folder> ...]
    e.g. python3 input/scripts/traj_to_md.py cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/logs/django__django-13406

Reads   <instance_folder>/trajectory.json
Writes  <instance_folder>/trajectory.md
"""
import json
import sys
from pathlib import Path

PREVIEW_LINES = 12  # output lines shown before the "show full output" fold


def text_of(msg):
    return "\n".join(c.get("text", "") for c in msg.get("content", []) if isinstance(c, dict)).strip()


def fence(body, lang=""):
    body = body.rstrip("\n")
    ticks = "````" if "```" in body else "```"
    return f"{ticks}{lang}\n{body}\n{ticks}"


def render_action(call):
    name = call["function"]["name"]
    try:
        args = json.loads(call["function"]["arguments"])
    except json.JSONDecodeError:
        return f"`{name}`\n\n" + fence(call["function"]["arguments"])

    if name == "execute_bash":
        return "**bash**\n\n" + fence(args.get("command", ""), "bash")

    if name == "str_replace_editor":
        cmd, path = args.get("command", ""), args.get("path", "")
        head = f"**editor `{cmd}`** `{path}`"
        if cmd == "str_replace":
            diff = "\n".join(["- " + l for l in args.get("old_str", "").splitlines()]
                             + ["+ " + l for l in args.get("new_str", "").splitlines()])
            return head + "\n\n" + fence(diff, "diff")
        if cmd == "create":
            return head + "\n\n" + fence(args.get("file_text", ""), "python" if path.endswith(".py") else "")
        if cmd == "insert":
            return head + f" (after line {args.get('insert_line')})\n\n" + fence(args.get("new_str", ""), "diff")
        if cmd == "view" and args.get("view_range"):
            return head + f" lines {args['view_range']}"
        return head

    return f"**{name}**\n\n" + fence(json.dumps(args, indent=2), "json")


def render_output(text):
    text = text.removeprefix("OBSERVATION:").strip("\n")
    lines = text.splitlines()
    if len(lines) <= PREVIEW_LINES:
        return fence(text)
    return (fence("\n".join(lines[:PREVIEW_LINES]) + f"\n... ({len(lines) - PREVIEW_LINES} more lines)")
            + "\n\n<details><summary>full output</summary>\n\n" + fence(text) + "\n\n</details>")


def convert(folder: Path):
    src = folder / "trajectory.json"
    if not src.exists():
        print(f"skip {folder.name}: no trajectory.json -- run: input/scripts/fetch_trajs.sh {folder.name}")
        return
    traj = json.loads(src.read_text())
    instance = folder.name
    tool_out = {m.get("tool_call_id"): text_of(m) for m in traj if m.get("role") == "tool"}
    steps = [m for m in traj if m.get("role") == "assistant"]
    issue = next((text_of(m) for m in traj if m.get("role") == "user"), "")

    out = [f"# {instance}", ""]
    out += ["## Task given to the model", "", "<details><summary>show</summary>", "", fence(issue), "", "</details>", ""]

    out += ["## Steps", ""]
    for i, m in enumerate(steps, 1):
        out.append(f"### Step {i}")
        out.append("")
        t = text_of(m)
        out.append("**Reasoning:** " + (t if t else "_(none)_"))
        out.append("")
        for call in m.get("tool_calls", []):
            out.append("**Action:** " + render_action(call))
            out.append("")
            if call.get("id") in tool_out:
                out.append("**Output:**")
                out.append("")
                out.append(render_output(tool_out[call["id"]]))
                out.append("")
        out.append("---")
        out.append("")

    dest = folder / "trajectory.md"
    dest.write_text("\n".join(out))
    print(f"wrote {dest}  ({len(steps)} steps)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for arg in sys.argv[1:]:
        convert(Path(arg))
