"""Experiment 4, Part B, step 2: patch behaviors (GPT-5.6 Sol) from the patch, the patch-analysis
agent's evidence and the reproduction rerun (before/after output). Not shown: the issue, the spec,
the agent's own report (agent_report_hidden), tests, labels, gold.

    python experiment-4b/part_b/infer_patch_behaviors.py --batch 00 --dry-run
    python experiment-4b/part_b/infer_patch_behaviors.py --batch 00 [--save-as NAME]
Needs outputs/part_b/<id>/patch_evidence.json and reproduction_rerun.json.
Writes outputs/part_b/<id>/patch_behaviors.json (or dev_versions/patch_behaviors_NAME.json).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
OUT = EXP / "outputs" / "part_b"
PROMPT_FILE = EXP / "prompts" / "infer_patch_behaviors.md"
LLM_CACHE = ROOT / "cache" / "experiment-4b" / "llm" / "B2_behaviors"
STEP = "B2_behaviors"
for p in (ROOT, ROOT / "experiment-3" / "stage_a", EXP / "part_b"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from analyze_patch import batch_ids, read_json, write_json  # noqa: E402
from intent_comparison.transport import extract_json  # noqa: E402
from llm import call  # noqa: E402
from retrieve_context import clip  # noqa: E402

COMPARED = ("changed", "new", "unchanged")
CERTAINTY = ("observed", "code_supported", "inferred", "unknown")


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def format_evidence(items: list[dict], show_notes: bool) -> str:
    if not items:
        return "(none)"
    out = []
    for e in items:
        block = (f"{e['evidence_id']} [{e['type']}, {e['role']}] {e['file_path']} lines "
                 f"{e['start_line']}-{e['end_line']} (patched code)\n```\n{e['content']}\n```")
        if show_notes and e.get("relevance"):
            block += f"\nAgent note: {e['relevance']}"
        out.append(block)
    return "\n\n".join(out)


def run_pairs(rerun: dict) -> list[dict]:
    """observation_pairs with ids R1, R2, ... (order of the Experiment 3 command index)."""
    return [{**p, "run_id": f"R{i}"} for i, p in enumerate(rerun.get("observation_pairs", []), 1)]


def format_runs(pairs: list[dict], limit: int) -> str:
    if not pairs:
        return "(none)"
    out = []
    for p in pairs:
        b, a = p["before"], p["after"]
        out.append(f"{p['run_id']} command: `{p['command']}`\n"
                   f"Original code (exit code {b['exit_code']}):\n```\n{clip(b['stdout'] + b['stderr'], limit)}\n```\n"
                   f"Patched code (exit code {a['exit_code']}):\n```\n{clip(a['stdout'] + a['stderr'], limit)}\n```")
    return "\n\n".join(out)


def build_prompt(template: str, diff: str, evidence: list[dict], pairs: list[dict], cfg: dict) -> str:
    return (template.replace("{EVIDENCE}", format_evidence(evidence, cfg["show_relevance_notes"]))
            .replace("{RUNS}", format_runs(pairs, cfg["max_output_chars_per_run"]))
            .replace("{PATCH}", diff))


def validate(answer, ids: set[str]) -> tuple[list[str], list[dict]]:
    if not isinstance(answer, dict):
        return ["response is not a JSON object"], []
    items = answer.get("behaviors")
    if not isinstance(items, list) or not items:
        return ["no behaviors list"], []
    errors, seen, out = [], set(), []
    for b in items:
        if not isinstance(b, dict):
            errors.append("behavior is not an object")
            continue
        bid = b.get("id")
        if not isinstance(bid, str) or not re.fullmatch(r"B\d+", bid):
            errors.append(f"bad id {bid!r} (expected B<n>)")
        elif bid in seen:
            errors.append(f"duplicate id {bid}")
        seen.add(bid)
        for k in ("condition", "effect"):
            if not isinstance(b.get(k), str) or not b[k].strip():
                errors.append(f"{bid}: empty {k}")
        if b.get("compared_to_before") not in COMPARED:
            errors.append(f"{bid}: compared_to_before must be one of {COMPARED}")
        if b.get("certainty") not in CERTAINTY:
            errors.append(f"{bid}: certainty must be one of {CERTAINTY}")
        ev = b.get("evidence_ids")
        if not isinstance(ev, list) or not all(isinstance(x, str) for x in ev):
            errors.append(f"{bid}: evidence_ids must be a list of ids")
        else:
            bad = [x for x in ev if x not in ids]
            if bad:
                errors.append(f"{bid}: unknown evidence ids {bad}")
            if b.get("certainty") == "observed" and not any(x.startswith("R") for x in ev):
                errors.append(f"{bid}: certainty 'observed' needs a command run id (R...)")
        out.append({k: b.get(k) for k in ("id", "condition", "effect", "compared_to_before", "certainty", "evidence_ids")})
    return errors, out if not errors else []


def run_one(iid: str, cfg: dict, top: dict, version: str, system: str, template: str,
            force: bool, dry_run: bool, save_as: str | None) -> str:
    d = OUT / iid
    pe_path, rr_path = d / "patch_evidence.json", d / "reproduction_rerun.json"
    if not pe_path.exists() or not rr_path.exists():
        return "missing input: " + ", ".join(p.name for p in (pe_path, rr_path) if not p.exists())
    pe, rr = read_json(pe_path), read_json(rr_path)
    if pe.get("pipeline_failure"):
        return "patch analysis was a pipeline failure; rerun analyze_patch.py first"
    diff = read_json(ROOT / top["patch_source"].format(instance_id=iid))["diff"]
    pairs = run_pairs(rr)
    prompt = build_prompt(template, diff, pe["evidence"], pairs, cfg)
    if dry_run:
        print(f"===== {iid} =====\n[SYSTEM]\n{system}\n\n[USER]\n{prompt}\n")
        return "dry-run"
    ids = {e["evidence_id"] for e in pe["evidence"]} | {p["run_id"] for p in pairs}
    attempts, behaviors, answer, sent = [], [], None, None
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                        max_tokens=top["max_tokens"], cache_dir=LLM_CACHE, prompt_version=version,
                        seed=cfg.get("seed"), force=force, variant=f"attempt{n}")
            sent = resp.params
        except RuntimeError as exc:
            attempts.append({"attempt": n, "errors": [str(exc)]})
            continue
        answer = extract_json(resp.text)
        errors, behaviors = validate(answer, ids)
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": round(resp.seconds, 1),
                         "served_model": resp.served_model, "usage": resp.usage, "errors": errors})
        if not errors:
            break
    ok = bool(behaviors)
    out = d / (f"dev_versions/patch_behaviors_{save_as}.json" if save_as else "patch_behaviors.json")
    write_json(out, {
        "instance_id": iid, "step": STEP, "status": "ok" if ok else "failed",
        "model": cfg["model"], "reasoning": cfg["reasoning"], "sent_params": sent,
        "temperature": (sent or {}).get("temperature", "not supported by model"),
        "seed": (sent or {}).get("seed"), "max_tokens": top["max_tokens"],
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest(),
        "saw": "candidate patch + patch-analysis evidence + reproduction rerun (no issue, no spec, no agent report)",
        "show_relevance_notes": cfg["show_relevance_notes"],
        "inputs_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (pe_path, rr_path)},
        "runs": [{"run_id": p["run_id"], "command_index": p["command_index"], "output_changed": p["output_changed"]}
                 for p in pairs],
        "attempts": attempts,
        "behaviors": behaviors,
        "unresolved_behavior_questions": (answer or {}).get("unresolved_behavior_questions") if ok else None,
    })
    if not ok:
        return f"failed (attempts={len(attempts)})"
    cert = [b["certainty"] for b in behaviors]
    return (f"ok ({len(behaviors)} behaviors: " + ", ".join(f"{c} {cert.count(c)}" for c in CERTAINTY if c in cert)
            + f"; runs {len(pairs)}; attempts={len(attempts)})")


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--reasoning")
    parser.add_argument("--save-as")
    args = parser.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["behaviors"])
    if args.model:
        cfg["model"] = args.model
    if args.reasoning:
        cfg["reasoning"] = args.reasoning
    version, system, template = load_prompt()
    file_sha = hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()
    if cfg.get("frozen_prompt_sha256") and (file_sha != cfg["frozen_prompt_sha256"]
                                            or version != cfg.get("frozen_prompt_version")):
        raise SystemExit(f"prompt file is not the frozen {cfg.get('frozen_prompt_version')}; not running")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, cfg, top, version, system, template, args.force, args.dry_run, args.save_as)}")


if __name__ == "__main__":
    main()
