"""Experiment 4g, step 4: grade the GOLD patch against one spec (Opus 4b, Kimi 4c or Qwen 4d).

    python experiment-4g/grade_gold.py --check                       # no API calls: code-path check (see below)
    python experiment-4g/grade_gold.py --spec opus --dry-run
    python experiment-4g/grade_gold.py --spec opus --ids <id> [<id> ...]

Grading exactly as for candidates (experiment-4c/part_b/grade_spec.py functions, frozen grade-v3, DeepSeek V4.1 Flash,
reasoning high), with the gold patch in place of the candidate:
  issue      experiment-3b/outputs/stage_a/<id>/instance.json
  spec       opus: experiment-4b/outputs/part_a, kimi: experiment-4c/outputs/part_a, qwen: experiment-4d/outputs/part_a
  patch      experiment-4g/gold_patch/<id>.json
  behaviors  experiment-4g/outputs/part_b/<id>/patch_behaviors.json (Sol, from the gold patch)
  runs       experiment-4g/outputs/part_b/<id>/reproduction_rerun.json (before vs gold)
--check rebuilds each spec's CANDIDATE grading prompts with this code and the candidate inputs and compares them with
the prompt_sha256 recorded in 4b / 4c / 4d, so the prompt-building path is the one the candidates were graded with.
Cache: cache/experiment-4g/llm/B3_grades_gold (variant "<spec>-attempt<n>"). Writes outputs/grades/<spec>/<id>/grades.json.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent
sys.path.insert(0, str(EXP / "part_b"))
import grade_spec as gs  # noqa: E402  (4g copy of 4c's grade_spec.py)

SPECS = {"opus": ROOT / "experiment-4b" / "outputs" / "part_a",
         "kimi": ROOT / "experiment-4c" / "outputs" / "part_a",
         "qwen": ROOT / "experiment-4d" / "outputs" / "part_a"}
CAND = {"opus": (ROOT / "experiment-4b" / "outputs" / "part_b", "dev_versions/grades_deepseek.json"),
        "kimi": (ROOT / "experiment-4c" / "outputs" / "part_b", "grades.json"),
        "qwen": (ROOT / "experiment-4d" / "outputs" / "part_b", "grades.json")}
LLM_CACHE = ROOT / "cache" / "experiment-4g" / "llm" / "B3_grades_gold"
OUT = EXP / "outputs" / "grades"


def build(spec, pb, rr, issue, diff, template, cfg):
    pairs = gs.run_pairs(rr)
    items, beh = gs.graded_ids(spec), gs.changed_behavior_ids(pb)
    prompt = (template.replace("{N_ITEMS}", str(len(items))).replace("{N_BEHAVIORS}", str(len(beh)))
              .replace("{BEHAVIOR_IDS}", ", ".join(beh) or "none").replace("{SPEC}", gs.format_spec(spec))
              .replace("{BEHAVIORS}", gs.format_behaviors(pb))
              .replace("{RUNS}", gs.format_runs(pairs, cfg["max_output_chars_per_run"]))
              .replace("{PATCH}", diff).replace("{ISSUE}", issue))
    return prompt, items, beh, pairs


def issue_of(iid):
    return gs.read_json(ROOT / "experiment-3b" / "outputs" / "stage_a" / iid / "instance.json")["problem_statement"]


def check(ids, system, template, cfg):
    for name in SPECS:
        cdir, gname = CAND[name]
        ok = bad = 0
        for iid in ids:
            spec = gs.read_json(SPECS[name] / iid / "issue_spec.json")
            pb, rr = gs.read_json(cdir / iid / "patch_behaviors.json"), gs.read_json(cdir / iid / "reproduction_rerun.json")
            diff = gs.read_json(ROOT / "experiment-3b" / "outputs" / "stage_b" / iid / "patch_static_context.json")["diff"]
            prompt, *_ = build(spec, pb, rr, issue_of(iid), diff, template, cfg)
            same = hashlib.sha256((system + "\n" + prompt).encode()).hexdigest() == gs.read_json(cdir / iid / gname)["prompt_sha256"]
            ok += same; bad += not same
        print(f"{name}: candidate prompts rebuilt identical to the recorded ones: {ok}/{ok + bad}")


def run_one(iid, name, cfg, top, version, system, template, dry_run):
    bdir = EXP / "outputs" / "part_b" / iid
    paths = {"spec": SPECS[name] / iid / "issue_spec.json", "behaviors": bdir / "patch_behaviors.json",
             "rerun": bdir / "reproduction_rerun.json", "gold": EXP / "gold_patch" / f"{iid}.json"}
    missing = [k for k, p in paths.items() if not p.exists()]
    if missing:
        return f"missing input: {missing}"
    spec, pb, rr = (gs.read_json(paths[k]) for k in ("spec", "behaviors", "rerun"))
    if spec.get("status") != "ok" or pb.get("status") != "ok":
        return f"input not ok (spec {spec.get('status')}, behaviors {pb.get('status')})"
    prompt, items, beh, pairs = build(spec, pb, rr, issue_of(iid), gs.read_json(paths["gold"])["diff"], template, cfg)
    if dry_run:
        return f"dry-run: {len(items)} items, {len(beh)} changed/new gold behaviors"
    ev_ids = {b["id"] for b in pb["behaviors"]} | {p["run_id"] for p in pairs} | {"PATCH"}
    attempts, grades, other, sent = [], [], [], None
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = gs.call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                           max_tokens=top["max_tokens"], cache_dir=LLM_CACHE, prompt_version=version,
                           seed=cfg.get("seed"), variant=f"{name}-attempt{n}")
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
    s = gs.scores(grades, other) if ok else None
    gs.write_json(OUT / name / iid / "grades.json", {
        "instance_id": iid, "step": "B3_grades_gold", "patch": "gold", "spec": name,
        "spec_source": str(paths["spec"].relative_to(ROOT)), "status": "ok" if ok else "failed",
        "model": cfg["model"], "reasoning": cfg["reasoning"], "sent_params": sent, "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode()).hexdigest(),
        "inputs_sha256": {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in paths.items()},
        "attempts": attempts, "grades": grades if ok else [], "other_behaviors": other if ok else [], "scores": s})
    if not ok:
        return f"failed (attempts={len(attempts)})"
    bad = [g["item_id"] for g in grades if g["p_violated"] >= 0.5]
    return f"ok: gold main {s['main']}; items gold violates: {bad or 'none'}; attempts={len(attempts)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", choices=list(SPECS))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--ids", nargs="+")
    g.add_argument("--batch")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["grading"])
    version, system, template = gs.load_prompt()
    if hashlib.sha256(gs.PROMPT_FILE.read_bytes()).hexdigest() != cfg["frozen_prompt_sha256"]:
        raise SystemExit("prompt file is not the frozen grade-v3; not running")
    all_ids = [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()]
    ids = a.ids or (gs.batch_ids(a.batch) if a.batch else all_ids)
    if a.check:
        check(ids, system, template, cfg); return
    if not a.spec:
        raise SystemExit("--spec is required (opus, kimi or qwen)")
    for iid in ids:
        print(f"{iid}: {run_one(iid, a.spec, cfg, top, version, system, template, a.dry_run)}")


if __name__ == "__main__":
    main()
