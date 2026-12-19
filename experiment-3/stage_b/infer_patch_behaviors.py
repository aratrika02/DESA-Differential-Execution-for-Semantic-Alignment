"""Stage B, Step 1: LLM #1 infers the patch's observable behavioral changes.

Sees only the patch, the changed files and the before/after code of edited
functions (patch_static_context.json). Never sees the hypotheses, their
probabilities, the issue, any gold patch or Stage A evidence.

    python experiment-3/stage_b/infer_patch_behaviors.py --batch 00
Writes outputs/stage_b/<id>/patch_behaviors.json.
"""

from __future__ import annotations

import argparse
import hashlib

from common_b import PROMPTS, LLM_CACHE, b_dir, batch_ids, load_config, load_prompt_file, out_file, read_json, write_json
from intent_comparison.transport import extract_json

PROMPT_NAME = "infer_patch_behaviors.md"
STEP = "B1_behaviors"
CERTAINTY = ("code_supported", "inferred", "unknown")


def format_files(ctx: dict) -> str:
    return "\n".join(f"- {f['file']} ({f['status']})" for f in ctx.get("files", []))


def format_snippets(ctx: dict) -> str:
    out = []
    for s in ctx.get("before_after_snippets", []):
        b = s["before"]["code"] if s.get("before") else "(not present before the patch)"
        a = s["after"]["code"] if s.get("after") else "(removed by the patch)"
        out.append(f"### {s['file']} :: {s['symbol']}\nBEFORE:\n{b}\n\nAFTER:\n{a}")
    if ctx.get("context_truncated"):
        out.append("(Code of these further edited blocks was left out for length: "
                   + ", ".join(ctx["context_truncated"]) + ")")
    return "\n\n".join(out)


def valid_ref(ref, ctx) -> bool:
    files = {f["file"]: max(f["before_line_count"], f["after_line_count"]) for f in ctx.get("files", [])}
    if not isinstance(ref, dict) or ref.get("file") not in files:
        return False
    lines = ref.get("lines")
    if not (isinstance(lines, list) and len(lines) in (1, 2) and all(isinstance(x, int) for x in lines)):
        return False
    s, e = lines[0], lines[-1]
    return 1 <= s <= e <= files[ref["file"]]


def validate(answer, ctx) -> list[str]:
    if not isinstance(answer, dict) or not isinstance(answer.get("behaviors"), list) or not answer["behaviors"]:
        return ["no behaviors list"]
    errors, ids = [], set()
    for b in answer["behaviors"]:
        if not isinstance(b, dict):
            errors.append("behavior is not an object")
            continue
        bid = b.get("id")
        if not isinstance(bid, str) or not bid or bid in ids:
            errors.append(f"missing or duplicate id {bid!r}")
        ids.add(bid)
        for k in ("condition", "observed_in_code", "effect"):
            if not isinstance(b.get(k), str) or not b[k].strip():
                errors.append(f"{bid}: empty {k}")
        if b.get("certainty") not in CERTAINTY:
            errors.append(f"{bid}: certainty {b.get('certainty')!r} not in {CERTAINTY}")
        refs = b.get("code_references") or []
        if b.get("certainty") != "unknown" and not any(valid_ref(r, ctx) for r in refs):
            errors.append(f"{bid}: no valid code reference (file in the patch, lines inside the file)")
    return errors


def run_one(iid: str, top: dict, force: bool = False, call=None, save_as: str | None = None,
            model: str | None = None) -> str:
    if call is None:
        from llm import call
    d = b_dir(iid)
    ctx = read_json(d / "patch_static_context.json")
    if ctx["apply_status"] != "applied":
        write_json(out_file(d, "patch_behaviors.json", save_as), {"instance_id": iid, "status": "unanalyzable",
                                                "reason": ctx["apply_status"]})
        return "unanalyzable (patch not applied)"
    cfg = dict(top["behaviors"], **({"model": model} if model else {}))
    version, system, template = load_prompt_file("infer_patch_behaviors.md")
    file_sha = hashlib.sha256((PROMPTS / PROMPT_NAME).read_bytes()).hexdigest()
    if cfg.get("frozen_prompt_sha256") and (file_sha != cfg["frozen_prompt_sha256"]
                                            or version != cfg.get("frozen_prompt_version")):
        raise SystemExit(f"prompt {PROMPT_NAME} is not the frozen {cfg.get('frozen_prompt_version')} "
                         f"(sha256 {file_sha[:12]} vs {cfg['frozen_prompt_sha256'][:12]}); not running")
    prompt = (template.replace("{FILES}", format_files(ctx)).replace("{PATCH}", ctx["diff"])
              .replace("{SNIPPETS}", format_snippets(ctx)))
    attempts, answer, sent = [], None, None
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                        max_tokens=top["max_tokens"], cache_dir=LLM_CACHE / STEP,
                        prompt_version=version, force=force, variant=f"attempt{n}")
        except RuntimeError as exc:
            attempts.append({"attempt": n, "errors": [str(exc)]})
            continue
        sent = sent or resp.params
        answer = extract_json(resp.text)
        errors = validate(answer, ctx)
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": resp.seconds,
                         "usage": resp.usage, "errors": errors})
        if not errors:
            break
        answer = None
    rec = {"instance_id": iid, "patch_id": ctx["patch_id"], "step": STEP,
           "status": "ok" if answer else "failed", "model": cfg["model"], "reasoning": cfg["reasoning"],
           "sent_params": sent, "prompt_version": version,
           "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode()).hexdigest(),
           "attempts": attempts,
           "behaviors": (answer or {}).get("behaviors", []),
           "unresolved_behavior_questions": (answer or {}).get("unresolved_behavior_questions", [])}
    write_json(out_file(d, "patch_behaviors.json", save_as), rec)
    certs = [b["certainty"] for b in rec["behaviors"]]
    return (f"{rec['status']} ({len(certs)} behaviors: {certs.count('code_supported')} code_supported, "
            f"{certs.count('inferred')} inferred, {certs.count('unknown')} unknown)")


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--model", help="override the configured model")
    parser.add_argument("--save-as", help="write to dev_versions/patch_behaviors_NAME.json")
    args = parser.parse_args()
    top = load_config("stage_b")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, top, args.force, save_as=args.save_as, model=args.model)}")


if __name__ == "__main__":
    main()
