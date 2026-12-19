"""Experiment 4, Part B: re-run Experiment 3's reproduction on the original and on the patched repo (no LLM).

Experiment 3 saved the reproduction agent's commands but not its script files; the files exist in
experiment-3b/outputs/stage_a/<id>/reproduction_transcript.json as write_file tool calls. This script
replays every write_file and run call in the original order, in one Modal sandbox:
  1. on the unpatched repo (check: does the replay give the same output as Experiment 3?),
  2. repo and /tmp/repro reset, candidate patch applied, replay again.
Commands run with the same prefix (conda env, cd /testbed) and per-command time limit as Experiment 3.

    python experiment-4g/part_b/rerun_reproduction.py --batch 00
Writes experiment-4g/outputs/part_b/<id>/reproduction_rerun.json.
"""

from __future__ import annotations

import argparse
import base64
import json
import posixpath
import re
import sys
import time
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
EXP3 = ROOT / "experiment-3"
OUT = EXP / "outputs" / "part_b"
SCRATCH = "/tmp/repro/"
for p in (ROOT, EXP3 / "stage_a", EXP / "part_b"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from analyze_patch import apply_patch, batch_ids, read_json, write_json  # noqa: E402


def actions_from_transcript(transcript: dict) -> list[dict]:
    """Ordered write_file / run calls of the Experiment 3 reproduction agent."""
    out = []
    for m in transcript["messages"]:
        if m.get("role") != "assistant":
            continue
        for c in m.get("tool_calls") or []:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                continue
            if not isinstance(args, dict):
                continue
            if name == "run":
                out.append({"kind": "run", "command": str(args.get("command", ""))})
            elif name == "write_file":
                path = posixpath.normpath(str(args.get("path", "")))
                if path.startswith(SCRATCH):   # Experiment 3 refused writes elsewhere
                    out.append({"kind": "write_file", "path": path, "content": str(args.get("content", ""))})
    return out


def norm(text: str) -> str:
    """Compare outputs loosely: whitespace, hex addresses and timings ignored."""
    text = re.sub(r"0x[0-9a-fA-F]+", "0x?", text or "")
    text = re.sub(r"\d+\.\d+s\b", "?s", text)
    return " ".join(text.split())


def replay(sb, actions: list[dict], prefix: str, timeout: int, out_chars: int) -> list[dict]:
    results, n = [], 0
    for a in actions:
        if a["kind"] == "write_file":
            data = base64.b64encode(a["content"].encode()).decode()
            sb.run(f"mkdir -p {json.dumps(posixpath.dirname(a['path']))} && echo {data} | base64 -d > {json.dumps(a['path'])}")
            continue
        n += 1
        try:
            res = sb.run(prefix + a["command"], timeout=timeout)
        except Exception as exc:
            res = {"exit_code": None, "stdout": "", "stderr": f"[sandbox error: {exc}]", "seconds": None}
        results.append({"index": n, "command": a["command"], "exit_code": res["exit_code"],
                        "seconds": res.get("seconds"), "stdout": res["stdout"][-out_chars:],
                        "stderr": res["stderr"][-out_chars:]})
    return results


def reset(sb, repo: str) -> None:
    sb.run(f"rm -rf {SCRATCH}")
    sb.run(f"cd {repo} && git checkout -q -- . && git clean -fdq")


def main() -> None:
    from sandbox import InstanceSandbox, history_is_clean

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = top["reproduction_rerun"]
    sbc = top["sandbox"]
    prefix = f"{sbc['env_setup']}; cd {sbc['repo_dir']}; "
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        a3 = ROOT / "experiment-3b" / "outputs" / "stage_a" / iid
        inst = read_json(a3 / "instance.json")
        rep = read_json(a3 / "reproduction.json")
        tr = a3 / "reproduction_transcript.json"
        if not tr.exists():   # 4g: Exp 3b did not copy the transcript for the 31 Exp 3 instances; it is in experiment-3
            tr = ROOT / "experiment-3" / "outputs" / "stage_a" / iid / "reproduction_transcript.json"
        actions = actions_from_transcript(read_json(tr))
        pc = read_json(ROOT / top["patch_source"].format(instance_id=iid))
        n_runs = sum(a["kind"] == "run" for a in actions)
        if n_runs != len(rep["commands"]):
            print(f"{iid}: WARNING transcript has {n_runs} run calls, reproduction.json {len(rep['commands'])} commands")
        started = time.time()
        try:
            with InstanceSandbox(iid, sbc) as sb:
                sb.clean_git_history()
                hb = sb.compare_to_base(inst["base_commit"])
                problems = history_is_clean(sb.git_state(), inst["base_commit"], hb, sbc.get("allowed_head_changes", ()))
                if problems:
                    print(f"{iid}: git history not clean, not run: {problems}")
                    continue
                base = replay(sb, actions, prefix, cfg["command_timeout_seconds"], cfg["output_chars"])
                reset(sb, sbc["repo_dir"])
                applied = apply_patch(sb, pc["diff"], pc.get("apply_method"), sbc["repo_dir"])
                if not applied["applied"]:
                    print(f"{iid}: patch did not apply: {applied['error'][:200]}")
                    continue
                patched = replay(sb, actions, prefix, cfg["command_timeout_seconds"], cfg["output_chars"])
        except Exception as exc:
            write_json(OUT / iid / "reproduction_rerun_error.json", {"instance_id": iid, "error": f"{type(exc).__name__}: {exc}"})
            print(f"{iid}: ERROR {type(exc).__name__}: {str(exc)[:200]}")
            continue
        exp3 = {c["index"]: c for c in rep["commands"]}
        for r in base:
            o = exp3.get(r["index"])
            r["same_as_experiment_3"] = bool(o) and norm(o["stdout"] + o["stderr"]) == norm(r["stdout"] + r["stderr"]) \
                and o["exit_code"] == r["exit_code"]
        obs = sorted({o["command_index"] for o in rep.get("observations", []) if o.get("verified")})
        pairs = []
        for i in obs:
            b = next((r for r in base if r["index"] == i), None)
            p = next((r for r in patched if r["index"] == i), None)
            if b and p:
                pairs.append({"command_index": i, "command": b["command"],
                              "before": {k: b[k] for k in ("exit_code", "stdout", "stderr")},
                              "after": {k: p[k] for k in ("exit_code", "stdout", "stderr")},
                              "before_same_as_experiment_3": b["same_as_experiment_3"],
                              "output_changed": norm(b["stdout"] + b["stderr"]) != norm(p["stdout"] + p["stderr"])
                              or b["exit_code"] != p["exit_code"]})
        write_json(OUT / iid / "reproduction_rerun.json", {
            "instance_id": iid, "step": "B0_reproduction_rerun", "llm_calls": 0,
            "experiment_3_status": rep["status"], "actions": len(actions), "commands": n_runs,
            "patch_apply_flags": applied.get("flags"), "seconds": round(time.time() - started, 1),
            "observation_commands": obs,
            "observation_pairs": pairs,          # what step 2 (Sol) sees: before/after output of these commands
            "base_runs": base, "patched_runs": patched})
        same = sum(r["same_as_experiment_3"] for r in base)
        print(f"{iid}: {n_runs} commands; base replay same as Exp 3 for {same}/{len(base)}; "
              f"observation commands {obs}: output changed after patch "
              f"{[p['output_changed'] for p in pairs]}; {round(time.time() - started)}s")


if __name__ == "__main__":
    main()
