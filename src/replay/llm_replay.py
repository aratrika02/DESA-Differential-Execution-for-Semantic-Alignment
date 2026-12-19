"""Deterministic replay of a service call: the Exp 4b DeepSeek grading step, re-run from the stored LLM answers.

The research code (experiment-4b/part_b/grade_spec.py, unchanged) rebuilds each grading prompt from the stored
inputs, derives the cache key from (system, prompt, model, request parameters, prompt version, attempt), reads the
stored answer, and validates and scores it. Here the API key is removed from the environment first, so a prompt
that does not rebuild byte-for-byte (cache miss) cannot reach the network: the step fails closed. The result is
compared with the saved grades (dev_versions/grades_deepseek.json): same prompt sha256, same grades, same scores.

The 31 instances shared with Experiment 4 were graded by Experiment 4's copy of the code, whose answers are cached
under cache/experiment-4/; the 17 new ones under cache/experiment-4b/. Both caches are tried, in that order.
"""
from __future__ import annotations

import os
import sys

import yaml

from src.replay.common import LOG, ROOT, read_json

MODEL = "deepseek/deepseek-v4.1-flash-1017"
CACHES = ("cache/experiment-4/llm/B3_grades", "cache/experiment-4b/llm/B3_grades")


def _grade_spec():
    p = ROOT / "experiment-4b" / "part_b"
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
    import grade_spec  # noqa: E402  (research code, unchanged)
    return grade_spec


def replay(ids: list[str]) -> dict:
    os.environ.pop("OPENROUTER_API_KEY", None)        # no live call is possible
    gs = _grade_spec()
    top = yaml.safe_load((ROOT / "experiment-4b" / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["grading"], model=MODEL)
    version, system, template = gs.load_prompt()
    captured = {}
    gs.write_json = lambda path, data: captured.__setitem__("data", data)   # never overwrite stored outputs
    out = {"instances": len(ids), "identical": 0, "differs": [], "cache_miss": []}
    for iid in ids:
        saved = read_json(f"experiment-4b/outputs/part_b/{iid}/dev_versions/grades_deepseek.json")
        got = None
        for c in CACHES:
            gs.LLM_CACHE = ROOT / c
            captured.clear()
            gs.run_one(iid, cfg, top, version, system, template, force=False, dry_run=False, save_as="deepseek")
            d = captured.get("data")
            # the answer that was used must come from the cache; earlier attempts may be missing from it only
            # where the original attempt also failed (an answer cut off at the token limit is never cached)
            if d and d["status"] == "ok" and d["attempts"][-1].get("cached") \
                    and len(d["attempts"]) == len(saved["attempts"]):
                got = d
                break
        if got is None:
            out["cache_miss"].append(iid)
            continue
        same = (got["prompt_sha256"] == saved["prompt_sha256"] and got["grades"] == saved["grades"]
                and got["other_behaviors"] == saved["other_behaviors"] and got["scores"] == saved["scores"])
        if same:
            out["identical"] += 1
        else:
            out["differs"].append(iid)
    for c in CACHES:
        for f in sorted((ROOT / c).glob("*.json")):
            LOG.add(f)
    return out
