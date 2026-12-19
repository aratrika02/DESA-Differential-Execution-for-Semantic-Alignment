"""Stage B, Step 2 (variant B0): LLM #2 judges each hypothesis separately.

One call per hypothesis. Sees the issue (context), that hypothesis
(description, behavior to keep, distinguishing scenario), LLM #1's behaviors
and the before/after code. Never sees the Stage A weights p_i or other
hypotheses. Baseline labels: SATISFIED (q = 1) / VIOLATED (q = 0); VIOLATED
must cite contradicting behaviors or code.

    python experiment-3/stage_b/judge_hypotheses_direct.py --batch 00
Writes outputs/stage_b/<id>/hypothesis_judgments_no_obligations.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json

from common_b import (PROMPTS, LLM_CACHE, b_dir, batch_ids, load_config, load_prompt_file, out_file,
                      read_json, stage_a_dir, write_json)
from infer_patch_behaviors import format_snippets, valid_ref
from intent_comparison.transport import extract_json

PROMPT_NAME = "judge_hypotheses_direct.md"
STEP = "B2_judge_direct"
LABELS = {"SATISFIED": 1, "VIOLATED": 0}


def format_hypothesis(h: dict) -> str:
    parts = [h["description"]]
    if h.get("preserved_behavior"):
        parts.append("Existing behavior to keep: " + " | ".join(map(str, h["preserved_behavior"])))
    if h.get("distinguishing_scenario"):
        parts.append(f"Scenario: {h['distinguishing_scenario']}")
    return "\n".join(parts)


def validate(answer, behavior_ids: set, ctx: dict) -> list[str]:
    if not isinstance(answer, dict):
        return ["response is not a JSON object"]
    errors = []
    if answer.get("judgment") not in LABELS:
        errors.append(f"judgment {answer.get('judgment')!r} not in {tuple(LABELS)}")
    sup, con = answer.get("supporting_behavior_ids") or [], answer.get("contradicting_behavior_ids") or []
    if not isinstance(sup, list) or not isinstance(con, list):
        errors.append("behavior id lists are not lists")
    else:
        unknown = [b for b in sup + con if b not in behavior_ids]
        if unknown:
            errors.append(f"unknown behavior ids {unknown}")
    refs = [r for r in (answer.get("code_references") or []) if valid_ref(r, ctx)]
    if answer.get("judgment") == "VIOLATED" and not con and not refs:
        errors.append("VIOLATED without contradicting behavior or code reference")
    if not str(answer.get("reason") or "").strip():
        errors.append("empty reason")
    return errors


def run_one(iid: str, top: dict, force: bool = False, call=None, save_as: str | None = None,
            model: str | None = None) -> str:
    if call is None:
        from llm import call
    d = b_dir(iid)
    beh = read_json(out_file(d, "patch_behaviors.json", save_as))
    hyps = read_json(stage_a_dir(iid) / "hypotheses_initial.json")["hypotheses"]
    rec = {"instance_id": iid, "patch_id": "openhands", "variant": "no_obligations", "step": STEP}
    if beh.get("status") != "ok":
        rec.update(status="unanalyzable" if beh.get("status") == "unanalyzable" else "behaviors_failed",
                   judgments=[])
        write_json(out_file(d, "hypothesis_judgments_no_obligations.json", save_as), rec)
        return rec["status"]
    ctx = read_json(d / "patch_static_context.json")
    cfg = dict(top["judge"], **({"model": model} if model else {}))
    version, system, template = load_prompt_file("judge_hypotheses_direct.md")
    file_sha = hashlib.sha256((PROMPTS / PROMPT_NAME).read_bytes()).hexdigest()
    if cfg.get("frozen_prompt_sha256") and (file_sha != cfg["frozen_prompt_sha256"]
                                            or version != cfg.get("frozen_prompt_version")):
        raise SystemExit(f"prompt {PROMPT_NAME} is not the frozen {cfg.get('frozen_prompt_version')} "
                         f"(sha256 {file_sha[:12]} vs {cfg['frozen_prompt_sha256'][:12]}); not running")
    issue = read_json(stage_a_dir(iid) / "instance.json")["problem_statement"]
    behaviors_text = json.dumps({"behaviors": beh["behaviors"],
                                 "unresolved_behavior_questions": beh["unresolved_behavior_questions"]},
                                indent=1, ensure_ascii=False)
    ids = {b["id"] for b in beh["behaviors"]}
    judgments, sent = [], None
    for h in hyps:
        prompt = (template.replace("{ISSUE}", issue).replace("{HYPOTHESIS}", format_hypothesis(h))
                  .replace("{BEHAVIORS}", behaviors_text).replace("{SNIPPETS}", format_snippets(ctx)))
        attempts, answer = [], None
        for n in range(1, top["max_attempts"] + 1):
            try:
                resp = call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                            max_tokens=top["max_tokens"], cache_dir=LLM_CACHE / STEP,
                            prompt_version=version, force=force, variant=f"{h['id']}-attempt{n}")
            except RuntimeError as exc:
                attempts.append({"attempt": n, "errors": [str(exc)]})
                continue
            sent = sent or resp.params
            answer = extract_json(resp.text)
            errors = validate(answer, ids, ctx)
            attempts.append({"attempt": n, "cached": resp.cached, "seconds": resp.seconds,
                             "usage": resp.usage, "errors": errors})
            if not errors:
                break
            answer = None
        j = {"hypothesis_id": h["id"], "attempts": attempts}
        if answer:
            j.update(judgment=answer["judgment"], q_i=LABELS[answer["judgment"]],
                     supporting_behavior_ids=answer.get("supporting_behavior_ids") or [],
                     contradicting_behavior_ids=answer.get("contradicting_behavior_ids") or [],
                     code_references=answer.get("code_references") or [], reason=answer["reason"])
        else:
            j.update(judgment=None, q_i=None)
        judgments.append(j)
    rec.update(status="ok" if all(j["judgment"] for j in judgments) else "failed",
               model=cfg["model"], reasoning=cfg["reasoning"], sent_params=sent, prompt_version=version,
               intent_weights_shown=False, judgments=judgments)
    write_json(out_file(d, "hypothesis_judgments_no_obligations.json", save_as), rec)
    return f"{rec['status']} " + ", ".join(f"{j['hypothesis_id']} {j['judgment']}" for j in judgments)


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--model", help="override the configured model")
    parser.add_argument("--save-as", help="read behaviors from and write judgments to dev_versions/*_NAME.json")
    args = parser.parse_args()
    top = load_config("stage_b")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, top, args.force, save_as=args.save_as, model=args.model)}")


if __name__ == "__main__":
    main()
