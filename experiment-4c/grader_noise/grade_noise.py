"""Experiment 4c, grader-noise baseline: rerun Experiment 4b's DeepSeek grading on unchanged inputs.

    python experiment-4c/grader_noise/grade_noise.py --tag noise1 --batch 00 --dry-run
    python experiment-4c/grader_noise/grade_noise.py --tag noise1 --ids <id> [<id> ...]

Inputs (read only, all from Experiment 4b): Opus spec experiment-4b/outputs/part_a/<id>/issue_spec.json,
patch behaviors and reproduction rerun experiment-4b/outputs/part_b/<id>/, issue and cleaned patch from
experiment-3b (as in 4b). Model, settings and the frozen grade-v3 prompt come from experiment-4c/config/part_b.yaml
and experiment-4c/prompts/grade_spec.md (identical to 4b's DeepSeek run).
Before any call, the rendered prompt's sha256 must equal the prompt_sha256 recorded in 4b's
dev_versions/grades_deepseek.json; otherwise the instance is skipped ("prompt differs").
The run tag only changes the local cache key (llm.call variant "<tag>-attempt<n>"); it is not sent to the model.
Cache: cache/experiment-4c/llm/B3_grades_noise. Writes grader_noise/outputs/<tag>/<id>/grades.json only.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
EXP = HERE.parent                                   # experiment-4c/
ROOT = EXP.parent
E4B = ROOT / "experiment-4b" / "outputs"
OUT = HERE / "outputs"
LLM_CACHE = ROOT / "cache" / "experiment-4c" / "llm" / "B3_grades_noise"
sys.path.insert(0, str(EXP / "part_b"))
import grade_spec as gs  # noqa: E402  (experiment-4c copy of 4b's grade_spec.py; functions reused unchanged)


def run_one(iid, tag, cfg, top, version, system, template, dry_run):
    paths = {"spec": E4B / "part_a" / iid / "issue_spec.json",
             "behaviors": E4B / "part_b" / iid / "patch_behaviors.json",
             "rerun": E4B / "part_b" / iid / "reproduction_rerun.json"}
    ref_path = E4B / "part_b" / iid / "dev_versions" / "grades_deepseek.json"
    missing = [str(p) for p in list(paths.values()) + [ref_path] if not p.exists()]
    if missing:
        return f"missing input: {missing}"
    spec, pb, rr, ref = (gs.read_json(p) for p in (paths["spec"], paths["behaviors"], paths["rerun"], ref_path))
    issue = gs.read_json(ROOT / "experiment-3b" / "outputs" / "stage_a" / iid / "instance.json")["problem_statement"]
    diff = gs.read_json(ROOT / top["patch_source"].format(instance_id=iid))["diff"]
    pairs = gs.run_pairs(rr)
    items = gs.graded_ids(spec)
    beh_ids = gs.changed_behavior_ids(pb)
    prompt = (template.replace("{N_ITEMS}", str(len(items)))
              .replace("{N_BEHAVIORS}", str(len(beh_ids)))
              .replace("{BEHAVIOR_IDS}", ", ".join(beh_ids) or "none")
              .replace("{SPEC}", gs.format_spec(spec))
              .replace("{BEHAVIORS}", gs.format_behaviors(pb))
              .replace("{RUNS}", gs.format_runs(pairs, cfg["max_output_chars_per_run"]))
              .replace("{PATCH}", diff)
              .replace("{ISSUE}", issue))
    prompt_sha = hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest()
    if prompt_sha != ref.get("prompt_sha256"):
        return "prompt differs from 4b's DeepSeek run; skipped"
    if ref.get("model") != cfg["model"]:
        return f"model differs from 4b's DeepSeek run ({ref.get('model')}); skipped"
    if dry_run:
        return "dry-run: prompt identical to 4b's"
    ev_ids = {b["id"] for b in pb["behaviors"]} | {p["run_id"] for p in pairs} | {"PATCH"}
    attempts, grades, other, sent = [], [], [], None
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = gs.call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                           max_tokens=top["max_tokens"], cache_dir=LLM_CACHE, prompt_version=version,
                           seed=cfg.get("seed"), variant=f"{tag}-attempt{n}")
            sent = resp.params
        except RuntimeError as exc:
            attempts.append({"attempt": n, "errors": [str(exc)]})
            continue
        answer = gs.extract_json(resp.text)
        errors, grades = gs.validate(answer, items, ev_ids)
        errors_o, other = gs.validate_other(answer, beh_ids, items)
        errors += errors_o
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": round(resp.seconds, 1),
                         "served_model": resp.served_model, "usage": resp.usage, "errors": errors})
        if not errors:
            break
    ok = bool(attempts) and not attempts[-1]["errors"]
    gs.write_json(OUT / tag / iid / "grades.json", {
        "instance_id": iid, "step": "B3_grades_noise", "run_tag": tag, "status": "ok" if ok else "failed",
        "model": cfg["model"], "reasoning": cfg["reasoning"], "sent_params": sent,
        "sent_params_same_as_4b": sent == ref.get("sent_params"),
        "prompt_version": version, "prompt_sha256": prompt_sha, "prompt_same_as_4b": True,
        "reference": str(ref_path.relative_to(ROOT)),
        "inputs_sha256": {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in paths.items()},
        "attempts": attempts,
        "grades": grades if ok else [], "other_behaviors": other if ok else [],
        "scores": gs.scores(grades, other) if ok else None,
    })
    if not ok:
        return f"failed (attempts={len(attempts)})"
    s = gs.scores(grades, other)
    return f"ok: main {s['main']} (4b: {ref['scores']['main']}), attempts={len(attempts)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="run name, e.g. noise1; only changes the cache key and output folder")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--batch")
    g.add_argument("--ids", nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["grading"])
    version, system, template = gs.load_prompt()
    file_sha = hashlib.sha256(gs.PROMPT_FILE.read_bytes()).hexdigest()
    if file_sha != cfg["frozen_prompt_sha256"] or version != cfg["frozen_prompt_version"]:
        raise SystemExit("prompt file is not the frozen grade-v3; not running")
    for iid in (gs.batch_ids(a.batch) if a.batch else a.ids):
        print(f"{iid}: {run_one(iid, a.tag, cfg, top, version, system, template, a.dry_run)}")


if __name__ == "__main__":
    main()
