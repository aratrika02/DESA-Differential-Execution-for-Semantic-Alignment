"""Experiment 4, Part B, step 3: grade the patched code against the Part A spec (Opus 5.5).

Sees: the issue, the spec (PRE / POST with given / INV: id + statement), the candidate patch,
Sol's patch behaviors (B ids) with its unresolved questions, and the reproduction rerun (R ids,
original and patched output). Not shown: tests, labels, gold, the agent's own report.
For every POST and INV: p_violated (any number in [0, 1]), reason, evidence ids.
Also, for every behavior marked changed/new: covered_by (POST/INV ids) or, when no item covers it,
p_unrequested_harm. Scores: main = max over p_violated of all items and p_unrequested_harm of uncovered
behaviors; fix = max over POST; preservation = max over INV; side_effects = max p_unrequested_harm.

    python experiment-4g/part_b/grade_spec.py --batch 00 --dry-run
    python experiment-4g/part_b/grade_spec.py --batch 00 [--save-as NAME]
Writes outputs/part_b/<id>/grades.json (or dev_versions/grades_NAME.json).
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import sys
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parent
OUT = EXP / "outputs" / "part_b"
PROMPT_FILE = EXP / "prompts" / "grade_spec.md"
LLM_CACHE = ROOT / "cache" / "experiment-4g" / "llm" / "B3_grades"
STEP = "B3_grades"
for p in (ROOT, ROOT / "experiment-3" / "stage_a", EXP / "part_b"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from analyze_patch import batch_ids, read_json, write_json  # noqa: E402
from infer_patch_behaviors import format_runs, run_pairs  # noqa: E402
from intent_comparison.transport import extract_json  # noqa: E402
from llm import call  # noqa: E402


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def format_spec(spec: dict) -> str:
    lines = ["Preconditions:"] + [f"{i['id']}: {i['statement']}" for i in spec["preconditions"]]
    lines += ["", "Postconditions:"] + [f"{i['id']} (given {', '.join(i['given'])}): {i['statement']}"
                                       for i in spec["postconditions"]]
    lines += ["", "Invariants:"] + ([f"{i['id']}: {i['statement']}" for i in spec["invariants"]] or ["(none)"])
    return "\n".join(lines)


def format_behaviors(pb: dict) -> str:
    out = [f"{b['id']} [{b['compared_to_before']}, {b['certainty']}; evidence {', '.join(b['evidence_ids']) or '-'}]\n"
           f"  Condition: {b['condition']}\n  Effect: {b['effect']}" for b in pb["behaviors"]]
    qs = pb.get("unresolved_behavior_questions") or []
    out.append("Open questions the description could not settle:\n" + ("\n".join(f"- {q}" for q in qs) if qs else "(none)"))
    return "\n\n".join(out)


def graded_ids(spec: dict) -> list[str]:
    return [i["id"] for i in spec["postconditions"]] + [i["id"] for i in spec["invariants"]]


def validate(answer, item_ids: list[str], ev_ids: set[str]) -> tuple[list[str], list[dict]]:
    if not isinstance(answer, dict) or not isinstance(answer.get("grades"), list):
        return ["no grades list"], []
    errors, by_id = [], {}
    for g in answer["grades"]:
        if not isinstance(g, dict):
            errors.append("grade is not an object")
            continue
        iid = g.get("item_id")
        if iid not in item_ids:
            errors.append(f"unknown item_id {iid!r}")
            continue
        if iid in by_id:
            errors.append(f"duplicate grade for {iid}")
        p = g.get("p_violated")
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1:
            errors.append(f"{iid}: p_violated must be a number in [0, 1], got {p!r}")
        if not isinstance(g.get("reason"), str) or not g["reason"].strip():
            errors.append(f"{iid}: empty reason")
        ev = g.get("evidence_ids")
        if not isinstance(ev, list) or not all(isinstance(x, str) for x in ev):
            errors.append(f"{iid}: evidence_ids must be a list of ids")
        elif [x for x in ev if x not in ev_ids]:
            errors.append(f"{iid}: unknown evidence ids {[x for x in ev if x not in ev_ids]}")
        by_id[iid] = {"item_id": iid, "p_violated": float(p) if isinstance(p, (int, float)) else p,
                      "reason": g.get("reason"), "evidence_ids": ev}
    missing = [i for i in item_ids if i not in by_id]
    if missing:
        errors.append(f"missing grades for {missing}")
    return errors, ([by_id[i] for i in item_ids] if not errors else [])


def changed_behavior_ids(pb: dict) -> list[str]:
    return [b["id"] for b in pb["behaviors"] if b["compared_to_before"] in ("changed", "new")]


def validate_other(answer, beh_ids: list[str], item_ids: list[str]) -> tuple[list[str], list[dict]]:
    """Part B of the grading: one entry per changed/new behavior; harm only when no item covers it."""
    rows = answer.get("other_behaviors") if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        return ["no other_behaviors list"], []
    errors, by_id = [], {}
    for r in rows:
        if not isinstance(r, dict):
            errors.append("other_behaviors entry is not an object")
            continue
        bid = r.get("behavior_id")
        if bid not in beh_ids:
            errors.append(f"other_behaviors: unexpected behavior_id {bid!r}")
            continue
        if bid in by_id:
            errors.append(f"other_behaviors: duplicate {bid}")
        cov = r.get("covered_by")
        if not isinstance(cov, list) or not all(isinstance(x, str) for x in cov):
            errors.append(f"{bid}: covered_by must be a list of item ids")
            cov = []
        elif [x for x in cov if x not in item_ids]:
            errors.append(f"{bid}: covered_by names unknown items {[x for x in cov if x not in item_ids]}")
        p = r.get("p_unrequested_harm")
        if not cov:
            if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1:
                errors.append(f"{bid}: not covered by any item, so p_unrequested_harm must be a number in [0, 1], got {p!r}")
        else:
            p = None   # covered behaviors are judged through their items
        if not isinstance(r.get("reason"), str) or not r["reason"].strip():
            errors.append(f"{bid}: empty reason")
        by_id[bid] = {"behavior_id": bid, "covered_by": cov,
                      "p_unrequested_harm": float(p) if isinstance(p, (int, float)) else None, "reason": r.get("reason")}
    missing = [b for b in beh_ids if b not in by_id]
    if missing:
        errors.append(f"other_behaviors: missing entries for {missing}")
    return errors, ([by_id[b] for b in beh_ids] if not errors else [])


def scores(grades: list[dict], other: list[dict] | None = None) -> dict:
    post = [g["p_violated"] for g in grades if g["item_id"].startswith("POST")]
    inv = [g["p_violated"] for g in grades if g["item_id"].startswith("INV")]
    harm = [o["p_unrequested_harm"] for o in (other or []) if o["p_unrequested_harm"] is not None]
    main = max(post + inv + harm)
    return {"main": main, "fix": max(post) if post else None,
            "preservation": max(inv) if inv else None,
            "side_effects": max(harm) if harm else None,
            "argmax_items": [g["item_id"] for g in grades if g["p_violated"] == main]
            + [o["behavior_id"] for o in (other or []) if o["p_unrequested_harm"] == main]}


def run_one(iid: str, cfg: dict, top: dict, version: str, system: str, template: str,
            force: bool, dry_run: bool, save_as: str | None) -> str:
    d = OUT / iid
    paths = {"spec": EXP / "outputs" / "part_a" / iid / "issue_spec.json",
             "behaviors": d / "patch_behaviors.json", "rerun": d / "reproduction_rerun.json"}
    missing = [k for k, p in paths.items() if not p.exists()]
    if missing:
        return f"missing input: {missing}"
    spec, pb, rr = (read_json(paths[k]) for k in ("spec", "behaviors", "rerun"))
    if spec.get("status") != "ok" or pb.get("status") != "ok":
        return f"input not ok (spec {spec.get('status')}, behaviors {pb.get('status')})"
    issue = read_json(ROOT / "experiment-3b" / "outputs" / "stage_a" / iid / "instance.json")["problem_statement"]
    diff = read_json(ROOT / top["patch_source"].format(instance_id=iid))["diff"]
    pairs = run_pairs(rr)
    items = graded_ids(spec)
    beh_ids = changed_behavior_ids(pb)
    prompt = (template.replace("{N_ITEMS}", str(len(items)))
              .replace("{N_BEHAVIORS}", str(len(beh_ids)))
              .replace("{BEHAVIOR_IDS}", ", ".join(beh_ids) or "none")
              .replace("{SPEC}", format_spec(spec))
              .replace("{BEHAVIORS}", format_behaviors(pb))
              .replace("{RUNS}", format_runs(pairs, cfg["max_output_chars_per_run"]))
              .replace("{PATCH}", diff)
              .replace("{ISSUE}", issue))
    if dry_run:
        print(f"===== {iid} =====\n[SYSTEM]\n{system}\n\n[USER]\n{prompt}\n")
        return "dry-run"
    ev_ids = {b["id"] for b in pb["behaviors"]} | {p["run_id"] for p in pairs} | {"PATCH"}
    attempts, grades, other, sent = [], [], [], None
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
        errors, grades = validate(answer, items, ev_ids)
        errors_o, other = validate_other(answer, beh_ids, items)
        errors += errors_o
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": round(resp.seconds, 1),
                         "served_model": resp.served_model, "usage": resp.usage, "errors": errors})
        if not errors:
            break
    ok = bool(attempts) and not attempts[-1]["errors"]
    out = d / (f"dev_versions/grades_{save_as}.json" if save_as else "grades.json")
    write_json(out, {
        "instance_id": iid, "step": STEP, "status": "ok" if ok else "failed",
        "model": cfg["model"], "reasoning": cfg["reasoning"], "sent_params": sent,
        "temperature": (sent or {}).get("temperature", "not supported by model"),
        "max_tokens": top["max_tokens"], "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest(),
        "saw": "issue + spec (id, statement, given) + patch + patch behaviors and open questions + reproduction rerun",
        "inputs_sha256": {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in paths.items()},
        "attempts": attempts,
        "grades": grades if ok else [],
        "other_behaviors": other if ok else [],
        "scores": scores(grades, other) if ok else None,
    })
    if not ok:
        return f"failed (attempts={len(attempts)})"
    s = scores(grades, other)
    unc = sum(o["p_unrequested_harm"] is not None for o in other)
    return (f"ok: main {s['main']} (fix {s['fix']}, preservation {s['preservation']}, side effects "
            f"{s['side_effects']}; max at {', '.join(s['argmax_items'])}); {len(grades)} items, "
            f"{len(other)} changed/new behaviors ({unc} not covered), attempts={len(attempts)}")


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
    cfg = dict(top["grading"])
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
