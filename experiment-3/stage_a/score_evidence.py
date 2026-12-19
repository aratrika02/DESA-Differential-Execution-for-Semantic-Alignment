"""Stage A, Step 3A: evidence-hypothesis compatibility scores (DeepSeek).

For every hypothesis H_i and evidence item E_j the judge gives r_ij in
{-2,-1,0,+1,+2}, with a justification for every nonzero score. The judge sees
the issue, the hypotheses (description, behavior to keep, distinguishing
scenario; never the priors) and the evidence (content, type, role, location;
the retrieval agent's relevance notes only if show_relevance_notes is true).
It does not compute probabilities. If the prompt would exceed max_prompt_chars,
the evidence is split into batches; the scoring definition is the same.

    python experiment-3/stage_a/score_evidence.py --batch 00

Needs hypotheses_initial.json and retrieved_evidence.json.
Writes outputs/stage_a/<id>/evidence_scores.json.
"""

from __future__ import annotations

import argparse
import hashlib
import re

from common import LLM_CACHE, PROMPTS, batch_ids, instance_dir, load_config, read_json, write_json
from intent_comparison.transport import extract_json

PROMPT_FILE = PROMPTS / "evaluate_evidence.md"
STEP = "A3A_evidence_scores"
SCALE = (-2, -1, 0, 1, 2)


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def format_hypotheses(hyps: list[dict]) -> str:
    out = []
    for h in hyps:
        parts = [f"{h['id']}: {h['description']}"]
        if h.get("preserved_behavior"):
            parts.append("  Existing behavior to keep: " + " | ".join(map(str, h["preserved_behavior"])))
        if h.get("distinguishing_scenario"):
            parts.append(f"  Distinguishing scenario: {h['distinguishing_scenario']}")
        out.append("\n".join(parts))
    return "\n\n".join(out)


def format_evidence(items: list[dict], show_notes: bool) -> str:
    out = []
    for e in items:
        if e["type"] == "execution_log":
            head = (f"{e['evidence_id']} [execution_log, {e['role']}] output of a reproduction command "
                    f"in the unpatched repository: `{e.get('command')}` (exit code {e.get('exit_code')})")
        else:
            head = (f"{e['evidence_id']} [{e['type']}, {e['role']}] "
                    f"{e['file_path']} lines {e['start_line']}-{e['end_line']}")
        block = f"{head}\n```\n{e['content']}\n```"
        if show_notes and e.get("relevance"):
            block += f"\nRetrieval note: {e['relevance']}"
        out.append(block)
    return "\n\n".join(out)


def build_prompt(template: str, issue: str, hyps: list[dict], items: list[dict], show_notes: bool) -> str:
    return (template.replace("{PAIRS}", str(len(hyps) * len(items)))
            .replace("{ISSUE}", issue)
            .replace("{HYPOTHESES}", format_hypotheses(hyps))
            .replace("{EVIDENCE}", format_evidence(items, show_notes)))


def split_evidence(template, issue, hyps, items, show_notes, max_chars) -> list[list[dict]]:
    batches, cur = [], []
    for e in items:
        if cur and len(build_prompt(template, issue, hyps, cur + [e], show_notes)) > max_chars:
            batches.append(cur)
            cur = []
        cur.append(e)
    if cur:
        batches.append(cur)
    return batches


def validate(answer, hyp_ids: list[str], ev_ids: list[str]) -> tuple[list[str], dict]:
    """Every (hypothesis, evidence) pair exactly once, score on the scale,
    justification for every nonzero score."""
    if not isinstance(answer, dict) or not isinstance(answer.get("scores"), list):
        return ["response has no scores list"], {}
    errors, got = [], {}
    for s in answer["scores"]:
        if not isinstance(s, dict):
            errors.append("score entry is not an object")
            continue
        h, e, v = s.get("hypothesis_id"), s.get("evidence_id"), s.get("score")
        if h not in hyp_ids or e not in ev_ids:
            errors.append(f"unknown pair ({h}, {e})")
            continue
        if (h, e) in got:
            errors.append(f"duplicate pair ({h}, {e})")
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v not in SCALE:
            errors.append(f"({h}, {e}): score {v!r} not in {SCALE}")
            continue
        just = str(s.get("justification") or "").strip()
        if v != 0 and not just:
            errors.append(f"({h}, {e}): nonzero score without justification")
            continue
        got[(h, e)] = (int(v), just)
    missing = [(h, e) for h in hyp_ids for e in ev_ids if (h, e) not in got]
    if missing:
        errors.append(f"{len(missing)} pairs missing, e.g. {missing[:3]}")
    return errors, got


def out_path(d, save_as):
    if not save_as:
        return d / "evidence_scores.json"
    (d / "dev_versions").mkdir(exist_ok=True)
    return d / "dev_versions" / f"evidence_scores_{save_as}.json"


def run_one(iid: str, cfg: dict, top: dict, version: str, system: str, template: str,
            force: bool, call=None, save_as: str | None = None) -> str:
    if call is None:
        from llm import call
    d = instance_dir(iid)
    inst = read_json(d / "instance.json")
    hyps = read_json(d / "hypotheses_initial.json")["hypotheses"]
    retrieved = read_json(d / "retrieved_evidence.json")
    if retrieved.get("pipeline_failure"):
        return "skipped: retrieval was a pipeline failure; rerun retrieve_context.py"
    items = retrieved["evidence"]
    hyp_ids, ev_ids = [h["id"] for h in hyps], [e["evidence_id"] for e in items]
    record = {"instance_id": iid, "step": STEP, "model": cfg["model"], "reasoning": cfg["reasoning"],
              "prompt_version": version, "show_relevance_notes": cfg["show_relevance_notes"],
              "K": len(hyps), "M": len(items), "hypothesis_ids": hyp_ids, "evidence_ids": ev_ids,
              "batches": [], "scores": [], "matrix": None, "sent_params": None}
    if not hyps or not items:
        record["status"] = "no_hypotheses" if not hyps else "no_evidence"
        write_json(out_path(d, save_as), record)
        return record["status"]
    all_scores = {}
    for b, chunk in enumerate(split_evidence(template, inst["problem_statement"], hyps, items,
                                             cfg["show_relevance_notes"], cfg["max_prompt_chars"]), 1):
        prompt = build_prompt(template, inst["problem_statement"], hyps, chunk, cfg["show_relevance_notes"])
        chunk_ids = [e["evidence_id"] for e in chunk]
        attempts, got = [], {}
        for n in range(1, top["max_attempts"] + 1):
            try:
                resp = call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                            max_tokens=top["max_tokens"], cache_dir=LLM_CACHE / STEP,
                            prompt_version=version, force=force, variant=f"batch{b}-attempt{n}")
            except RuntimeError as exc:
                attempts.append({"attempt": n, "errors": [str(exc)]})
                continue
            record["sent_params"] = record["sent_params"] or resp.params
            errors, got = validate(extract_json(resp.text), hyp_ids, chunk_ids)
            attempts.append({"attempt": n, "cached": resp.cached, "seconds": resp.seconds,
                             "usage": resp.usage, "errors": errors})
            if not errors:
                break
            got = {}
        record["batches"].append({"batch": b, "evidence_ids": chunk_ids, "attempts": attempts,
                                  "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode()).hexdigest(),
                                  "ok": bool(got)})
        all_scores.update(got)
    ok = all(b["ok"] for b in record["batches"])
    record["status"] = "ok" if ok else "failed"
    if ok:
        record["scores"] = [{"hypothesis_id": h, "evidence_id": e, "score": all_scores[(h, e)][0],
                             "justification": all_scores[(h, e)][1]} for h in hyp_ids for e in ev_ids]
        record["matrix"] = [[all_scores[(h, e)][0] for e in ev_ids] for h in hyp_ids]
    write_json(out_path(d, save_as), record)
    return (f"{record['status']} (K={len(hyps)}, M={len(items)}, batches={len(record['batches'])}"
            + (f", row sums {[sum(r) for r in record['matrix']]})" if ok else ")"))


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="print the prompt, no LLM call")
    parser.add_argument("--model", help="override the configured model")
    parser.add_argument("--reasoning", help="override the configured reasoning effort")
    parser.add_argument("--save-as", help="write to dev_versions/evidence_scores_NAME.json")
    args = parser.parse_args()
    top = load_config()
    cfg = dict(top["evidence_scoring"])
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
        if args.dry_run:
            d = instance_dir(iid)
            hyps = read_json(d / "hypotheses_initial.json")["hypotheses"]
            items = read_json(d / "retrieved_evidence.json")["evidence"]
            print(f"===== {iid} =====\n[SYSTEM]\n{system}\n\n[USER]\n" + build_prompt(
                template, read_json(d / "instance.json")["problem_statement"], hyps, items,
                cfg["show_relevance_notes"]))
            continue
        print(f"{iid}: {run_one(iid, cfg, top, version, system, template, args.force, save_as=args.save_as)}")


if __name__ == "__main__":
    main()
