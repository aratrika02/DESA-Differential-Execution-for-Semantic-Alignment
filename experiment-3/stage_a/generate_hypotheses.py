"""Stage A, Step 1: user-intent hypotheses and initial priors (issue only).

    python experiment-3/stage_a/generate_hypotheses.py --batch 00
    python experiment-3/stage_a/generate_hypotheses.py --ids django__django-14434 --dry-run
    python experiment-3/stage_a/generate_hypotheses.py --batch 00 --model z-ai/glm-5.3

Needs outputs/stage_a/<id>/instance.json (run prepare_instance.py first).
Writes outputs/stage_a/<id>/hypotheses_initial.json.
--dry-run prints the prompt for each instance and makes no LLM call.
--model / --reasoning override config/stage_a.yaml for this run (recorded in the output).
--save-as NAME writes outputs/stage_a/<id>/dev_versions/hypotheses_initial_NAME.json
instead of hypotheses_initial.json (for side-by-side dev comparisons).
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re

from common import (LLM_CACHE, PROMPTS, batch_ids, instance_dir, load_config,
                    read_json, write_json)
from intent_comparison.transport import extract_json
from llm import call

PROMPT_FILE = PROMPTS / "generate_hypotheses.md"
STEP = "A1_hypotheses"


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def build_user_prompt(template: str, issue: str, max_hypotheses: int) -> str:
    return template.replace("{MAX_HYPOTHESES}", str(max_hypotheses)).replace("{ISSUE}", issue)


def validate(answer: dict | None, cfg: dict) -> tuple[list[str], list[dict]]:
    """Programmatic checks from the handoff. Returns (errors, hypotheses with
    normalized priors). Priors off from 1 by at most the tolerance are normalized."""
    if not isinstance(answer, dict):
        return ["response is not a JSON object"], []
    hyps = answer.get("hypotheses")
    if not isinstance(hyps, list) or not hyps:
        return ["no hypotheses list"], []
    errors = []
    if not cfg["min_hypotheses"] <= len(hyps) <= cfg["max_hypotheses"]:
        errors.append(f"{len(hyps)} hypotheses, allowed "
                      f"{cfg['min_hypotheses']}-{cfg['max_hypotheses']}")
    ids = [h.get("id") if isinstance(h, dict) else None for h in hyps]
    if any(not isinstance(i, str) or not i.strip() for i in ids):
        errors.append("missing hypothesis id")
    elif len(set(ids)) != len(ids):
        errors.append("duplicate hypothesis ids")
    priors = []
    for h in hyps:
        if not isinstance(h, dict):
            errors.append("hypothesis is not an object")
            continue
        if not isinstance(h.get("description"), str) or not h["description"].strip():
            errors.append(f"{h.get('id')}: empty description")
        p = h.get("prior")
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or p <= 0:
            errors.append(f"{h.get('id')}: prior must be a positive number, got {p!r}")
        else:
            priors.append(float(p))
    if errors:
        return errors, []
    total = sum(priors)
    if abs(total - 1.0) > cfg["prior_sum_tolerance"]:
        return [f"priors sum to {total:.4f}, not 1 (tolerance {cfg['prior_sum_tolerance']})"], []
    out = []
    for h, p in zip(hyps, priors):
        out.append({
            "id": h["id"],
            "description": h["description"],
            "issue_evidence": h.get("issue_evidence"),
            "preserved_behavior": h.get("preserved_behavior"),
            "assumptions": h.get("assumptions"),
            "distinguishing_scenario": h.get("distinguishing_scenario"),
            "prior_raw": p,
            "prior": p / total,
        })
    return [], out


def run_one(iid: str, cfg: dict, top: dict, version: str, system: str, template: str,
            force: bool, dry_run: bool, save_as: str | None = None) -> str:
    inst = read_json(instance_dir(iid) / "instance.json")
    prompt = build_user_prompt(template, inst["problem_statement"], cfg["max_hypotheses"])
    if dry_run:
        print(f"===== {iid} =====\n[SYSTEM]\n{system}\n\n[USER]\n{prompt}\n")
        return "dry-run"
    attempts = []
    hyps, answer, sent = [], None, None
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                        max_tokens=top["max_tokens"], cache_dir=LLM_CACHE / STEP,
                        prompt_version=version, seed=cfg.get("seed"), force=force,
                        variant=f"attempt{n}")
            sent = resp.params
        except RuntimeError as exc:
            attempts.append({"attempt": n, "errors": [str(exc)]})
            continue
        answer = extract_json(resp.text)
        errors, hyps = validate(answer, cfg)
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": round(resp.seconds, 1),
                         "served_model": resp.served_model, "usage": resp.usage,
                         "errors": errors})
        if not errors:
            break
    status = "ok" if hyps else "failed"
    if save_as:
        out = instance_dir(iid) / "dev_versions" / f"hypotheses_initial_{save_as}.json"
        out.parent.mkdir(exist_ok=True)
    else:
        out = instance_dir(iid) / "hypotheses_initial.json"
    write_json(out, {
        "instance_id": iid,
        "step": STEP,
        "status": status,
        "model": cfg["model"],
        "reasoning": cfg["reasoning"],
        "sent_params": sent,  # what reached OpenRouter; temperature/seed only where supported
        "temperature": (sent or {}).get("temperature", "not supported by model"),
        "seed": (sent or {}).get("seed"),
        "max_tokens": top["max_tokens"],
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest(),
        "attempts": attempts,
        "K": len(hyps),
        "priors_normalized": bool(hyps) and any(abs(h["prior"] - h["prior_raw"]) > 1e-12 for h in hyps),
        "explicit_requirements": (answer or {}).get("explicit_requirements") if hyps else None,
        "hypotheses": hyps,
    })
    return f"{status} (K={len(hyps)}, attempts={len(attempts)})"


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true", help="ignore the LLM cache")
    parser.add_argument("--dry-run", action="store_true", help="print prompts, no LLM call")
    parser.add_argument("--model", help="override the configured model")
    parser.add_argument("--reasoning", help="override the configured reasoning effort")
    parser.add_argument("--save-as", help="write to dev_versions/hypotheses_initial_NAME.json")
    args = parser.parse_args()
    top = load_config()
    cfg = dict(top["hypotheses"])
    if args.model:
        cfg["model"] = args.model
    if args.reasoning:
        cfg["reasoning"] = args.reasoning
    version, system, template = load_prompt()
    file_sha = hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()
    if cfg.get("frozen_prompt_sha256") and (file_sha != cfg["frozen_prompt_sha256"]
                                            or version != cfg.get("frozen_prompt_version")):
        raise SystemExit(f"prompt file is not the frozen {cfg.get('frozen_prompt_version')} "
                         f"(sha256 {file_sha[:12]} vs {cfg['frozen_prompt_sha256'][:12]}); not running")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, cfg, top, version, system, template, args.force, args.dry_run, args.save_as)}")


if __name__ == "__main__":
    main()
