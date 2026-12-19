"""Spec damage (measure 4), step 2: grade the candidate patch against a damaged Opus spec.

    python experiment-4c/spec_damage/grade_damage.py --cond D1 --dry-run
    python experiment-4c/spec_damage/grade_damage.py --cond D1 --ids <id> [<id> ...]

Everything as in Experiment 4b's DeepSeek grading (frozen grade-v3 prompt, deepseek/deepseek-v4.1-flash-1017,
reasoning high, Sol behaviors, reproduction rerun, issue, cleaned patch), except the spec: outputs/<cond>/<id>/issue_spec.json.
Input check before any call: the same code rebuilt with the undamaged 4b spec must give exactly 4b's recorded
prompt_sha256 (so the spec is the only thing that changed); otherwise the instance is skipped.
Instances where the condition removed nothing are skipped ("nothing removed; 4b grade applies").
Cache: cache/experiment-4c/llm/B3_grades_damage (variant "<cond>-attempt<n>"). Writes outputs/<cond>/<id>/grades.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
E4B = ROOT / "experiment-4b" / "outputs"
OUT = HERE / "outputs"
LLM_CACHE = ROOT / "cache" / "experiment-4c" / "llm" / "B3_grades_damage"
sys.path.insert(0, str(EXP / "part_b"))
import grade_spec as gs  # noqa: E402


def build(spec, pb, pairs, issue, diff, template, cfg):
    items, beh = gs.graded_ids(spec), gs.changed_behavior_ids(pb)
    prompt = (template.replace("{N_ITEMS}", str(len(items))).replace("{N_BEHAVIORS}", str(len(beh)))
              .replace("{BEHAVIOR_IDS}", ", ".join(beh) or "none").replace("{SPEC}", gs.format_spec(spec))
              .replace("{BEHAVIORS}", gs.format_behaviors(pb))
              .replace("{RUNS}", gs.format_runs(pairs, cfg["max_output_chars_per_run"]))
              .replace("{PATCH}", diff).replace("{ISSUE}", issue))
    return prompt, items, beh


def run_one(iid, cond, cfg, top, version, system, template, dry_run):
    dspec = gs.read_json(OUT / cond / iid / "issue_spec.json")
    if not dspec["damage"]["removed"]:
        return "nothing removed; 4b grade applies (not regraded)"
    base = gs.read_json(E4B / "part_a" / iid / "issue_spec.json")
    pb = gs.read_json(E4B / "part_b" / iid / "patch_behaviors.json")
    rr = gs.read_json(E4B / "part_b" / iid / "reproduction_rerun.json")
    ref = gs.read_json(E4B / "part_b" / iid / "dev_versions" / "grades_deepseek.json")
    issue = gs.read_json(ROOT / "experiment-3b" / "outputs" / "stage_a" / iid / "instance.json")["problem_statement"]
    diff = gs.read_json(ROOT / top["patch_source"].format(instance_id=iid))["diff"]
    pairs = gs.run_pairs(rr)
    p0, _, _ = build(base, pb, pairs, issue, diff, template, cfg)
    if hashlib.sha256((system + "\n" + p0).encode()).hexdigest() != ref.get("prompt_sha256"):
        return "inputs differ from 4b's DeepSeek run; skipped"
    prompt, items, beh = build(dspec, pb, pairs, issue, diff, template, cfg)
    if dry_run:
        return f"dry-run: inputs match 4b; removed {dspec['damage']['removed']}; {len(items)} items left"
    ev_ids = {b["id"] for b in pb["behaviors"]} | {p["run_id"] for p in pairs} | {"PATCH"}
    attempts, grades, other, sent = [], [], [], None
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = gs.call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                           max_tokens=top["max_tokens"], cache_dir=LLM_CACHE, prompt_version=version,
                           seed=cfg.get("seed"), variant=f"{cond}-attempt{n}")
            sent = resp.params
        except RuntimeError as exc:
            attempts.append({"attempt": n, "errors": [str(exc)]})
            continue
        answer = gs.extract_json(resp.text)
        errors, grades = gs.validate(answer, items, ev_ids)
        errors_o, other = gs.validate_other(answer, beh, items)
        errors += errors_o
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": round(resp.seconds, 1),
                         "served_model": resp.served_model, "usage": resp.usage, "errors": errors})
        if not errors:
            break
    ok = bool(attempts) and not attempts[-1]["errors"]
    s = None
    if ok:
        harm = [o["p_unrequested_harm"] for o in other if o["p_unrequested_harm"] is not None]
        if grades:
            s = gs.scores(grades, other)
        else:              # every POST/INV removed: no spec items left; main = max harm (0.0 if none)
            s = {"main": max(harm) if harm else 0.0, "fix": None, "preservation": None,
                 "side_effects": max(harm) if harm else None,
                 "argmax_items": [o["behavior_id"] for o in other if harm and o["p_unrequested_harm"] == max(harm)]}
    gs.write_json(OUT / cond / iid / "grades.json", {
        "instance_id": iid, "step": "B3_grades_damage", "condition": cond, "removed": dspec["damage"]["removed"],
        "status": "ok" if ok else "failed", "model": cfg["model"], "reasoning": cfg["reasoning"], "sent_params": sent,
        "sent_params_same_as_4b": sent == ref.get("sent_params"), "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode()).hexdigest(),
        "attempts": attempts, "grades": grades if ok else [], "other_behaviors": other if ok else [], "scores": s})
    if not ok:
        return f"failed (attempts={len(attempts)})"
    return f"ok: main {s['main']} (4b: {ref['scores']['main']}); removed {dspec['damage']['removed']}; attempts={len(attempts)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cond", required=True, choices=["D1", "D2", "D3"])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--ids", nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["grading"])
    version, system, template = gs.load_prompt()
    if hashlib.sha256(gs.PROMPT_FILE.read_bytes()).hexdigest() != cfg["frozen_prompt_sha256"]:
        raise SystemExit("prompt file is not the frozen grade-v3; not running")
    ids = a.ids or sorted(p.name for p in (OUT / a.cond).iterdir() if p.is_dir())
    for iid in ids:
        print(f"{iid}: {run_one(iid, a.cond, cfg, top, version, system, template, a.dry_run)}")


if __name__ == "__main__":
    main()
