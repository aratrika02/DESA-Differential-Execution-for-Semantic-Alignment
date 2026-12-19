"""Experiment 4g, step 3 (gold behaviors) through OpenRouter's Batch API with GPT-6.2 Sol.

Same prompt (frozen patch-behaviors-v1), same inputs and same checks as infer_patch_behaviors.py (functions imported
from it); only the model (config behaviors_batch: openai/gpt-6.2-sol:batch, max_tokens 32,000) and the transport
(one asynchronous batch) differ. Candidates in 4/4b/4c/4d were described by openai/gpt-5.6-sol (limitation, owner's choice).

    python experiment-4g/part_b/batch_behaviors.py submit [--patch gold|candidate] --dry-run
    python experiment-4g/part_b/batch_behaviors.py submit [--patch gold|candidate] [--ids ...] [--name NAME]
    python experiment-4g/part_b/batch_behaviors.py status  --job <job>
    python experiment-4g/part_b/batch_behaviors.py collect --job <job>
    python experiment-4g/part_b/batch_behaviors.py recheck --job <job>

submit   one request per instance that has patch_evidence.json + reproduction_rerun.json and no "ok" patch_behaviors.json
         (so submitting again after collect retries only the failures); job record in outputs/batch_jobs/<job>.json.
collect  when the batch is completed: saves the raw response (<job>_results.json), checks every answer with validate()
         and writes outputs/part_b/<id>/patch_behaviors.json (status ok / failed; attempts keep earlier batches).
recheck  re-runs the checks on the saved raw response, no API call.
Batches finish within 24 h (often sooner). There is no cancel endpoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
sys.path.insert(0, str(HERE))
import infer_patch_behaviors as ip  # noqa: E402  (prompt, inputs, validate: unchanged)
from llm import request_params  # noqa: E402

API = "https://openrouter.ai/api/v1/batches"
JOBS = EXP / "outputs" / "batch_jobs"
# --patch gold (default): gold diff, 4g's own 2a/2b outputs; writes outputs/part_b/<id>/patch_behaviors.json
# --patch candidate: the candidate diff and 4b's 2a/2b outputs (read only, unchanged); writes
#                    outputs/candidate_behaviors/<id>/patch_behaviors.json (4b/4c/4d files are not touched)
KINDS = {
    "gold": {"inputs": EXP / "outputs" / "part_b", "out": EXP / "outputs" / "part_b",
             "diff": lambda top, iid: ROOT / top["patch_source"].format(instance_id=iid),
             "saw": "gold patch + patch-analysis evidence + reproduction rerun (no issue, no spec, no agent report)"},
    "candidate": {"inputs": ROOT / "experiment-4b" / "outputs" / "part_b", "out": EXP / "outputs" / "candidate_behaviors",
                  "diff": lambda top, iid: ROOT / "experiment-3b" / "outputs" / "stage_b" / iid / "patch_static_context.json",
                  "saw": "candidate patch + patch-analysis evidence + reproduction rerun (no issue, no spec, no agent report)"},
}


def http(method, url, body=None):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code} from {url}: {e.read().decode('utf-8', 'replace')[:2000]}")


def setup():
    top = yaml.safe_load((EXP / "config" / "part_b.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["behaviors"])                 # prompt lock, notes, run-output limit (as candidates)
    bb = top["behaviors_batch"]
    cfg.update(model=bb["model"], reasoning=bb["reasoning"], seed=bb.get("seed"))
    version, system, template = ip.load_prompt()
    sha = hashlib.sha256(ip.PROMPT_FILE.read_bytes()).hexdigest()
    if sha != cfg["frozen_prompt_sha256"] or version != cfg["frozen_prompt_version"]:
        raise SystemExit("prompt file is not the frozen patch-behaviors-v1; not running")
    return top, cfg, bb["max_tokens"], version, system, template


def inputs(iid, top, cfg, template, kind="gold"):
    d = KINDS[kind]["inputs"] / iid
    pe_path, rr_path = d / "patch_evidence.json", d / "reproduction_rerun.json"
    if not pe_path.exists() or not rr_path.exists():
        return None
    pe, rr = ip.read_json(pe_path), ip.read_json(rr_path)
    if pe.get("pipeline_failure"):
        return None
    diff = ip.read_json(KINDS[kind]["diff"](top, iid))["diff"]
    pairs = ip.run_pairs(rr)
    return {"prompt": ip.build_prompt(template, diff, pe["evidence"], pairs, cfg), "pairs": pairs,
            "ids": {e["evidence_id"] for e in pe["evidence"]} | {p["run_id"] for p in pairs},
            "paths": (pe_path, rr_path)}


def all_ids():
    return [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()]


def submit(a):
    top, cfg, max_tokens, version, system, template = setup()
    params = request_params(cfg["model"], cfg["reasoning"], max_tokens, cfg.get("seed"))
    todo, skipped = [], []
    for iid in (a.ids or all_ids()):
        p = KINDS[a.patch]["out"] / iid / "patch_behaviors.json"
        if p.exists() and ip.read_json(p).get("status") == "ok":
            continue
        x = inputs(iid, top, cfg, template, a.patch)
        (todo if x else skipped).append((iid, x) if x else iid)
    if skipped:
        print(f"not submitted (no patch_evidence / reproduction_rerun yet, or agent pipeline failure): {skipped}")
    if not todo:
        print("nothing to submit"); return
    reqs = [{"custom_id": iid, "body": {"model": cfg["model"], "messages": [{"role": "system", "content": system},
                                                                           {"role": "user", "content": x["prompt"]}],
                                        **params}} for iid, x in todo]
    job = a.name or f"{a.patch}_behaviors_{time.strftime('%Y%m%d-%H%M%S')}"
    body = {"endpoint": "/v1/chat/completions", "model": cfg["model"], "requests": reqs}
    print(f"job {job}: {len(reqs)} requests, model {cfg['model']}, params {params}, "
          f"body {len(json.dumps(body).encode()) / 1e6:.1f} MB")
    if a.dry_run:
        first = json.loads(json.dumps(reqs[0])); first["body"]["messages"][1]["content"] = first["body"]["messages"][1]["content"][:400] + " ..."
        print(json.dumps(first, indent=1)[:2500]); print("--dry-run: nothing sent"); return
    JOBS.mkdir(parents=True, exist_ok=True)
    if (JOBS / f"{job}.json").exists():
        raise SystemExit(f"job record {job} already exists")
    resp = http("POST", API, body)
    ip.write_json(JOBS / f"{job}.json", {"job": job, "batch_id": resp.get("id"), "status_at_submit": resp.get("status"),
                                         "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": cfg["model"], "patch": a.patch,
                                         "params": params, "max_tokens": max_tokens, "prompt_version": version,
                                         "instance_ids": [i for i, _ in todo], "submit_response": resp})
    print(f"submitted: batch id {resp.get('id')}, status {resp.get('status')}; job record outputs/batch_jobs/{job}.json")


def load_job(name):
    p = JOBS / f"{name}.json"
    if not p.exists():
        raise SystemExit(f"no job record {p}")
    return ip.read_json(p)


def status(a):
    job = load_job(a.job)
    b = http("GET", f"{API}/{job['batch_id']}")
    print(f"{a.job}: {b.get('status')}  counts {b.get('request_counts')}  usage {b.get('usage')}  "
          f"results {'ready' if b.get('results') else 'not yet'}")
    if b.get("error"):
        print("error:", b["error"])


def write_results(name, job, b):
    top, cfg, max_tokens, version, system, template = setup()
    by_id = {r.get("custom_id"): r for r in b["results"]}
    kind = job.get("patch", "gold")
    n_ok = n_fail = n_cut = 0
    for iid in job["instance_ids"]:
        x = inputs(iid, top, cfg, template, kind)
        p = KINDS[kind]["out"] / iid / "patch_behaviors.json"
        prev = [t for t in (ip.read_json(p).get("attempts", []) if p.exists() else []) if t.get("batch_id") != job["batch_id"]]
        att = {"attempt": len(prev) + 1, "via": "batch", "batch_id": job["batch_id"], "job": name}
        answer, behaviors, errors = None, [], []
        r = by_id.get(iid)
        if r is None:
            errors = ["no result for this request in the batch"]
        elif r.get("error"):
            errors = [f"batch error: {r['error']}"]
        else:
            rb = (r.get("response") or {}).get("body") or {}
            ch = (rb.get("choices") or [{}])[0]
            text = (ch.get("message") or {}).get("content") or ""
            att.update(finish_reason=ch.get("finish_reason"), served_model=rb.get("model"), usage=rb.get("usage"))
            n_cut += ch.get("finish_reason") == "length"
            if not text.strip():
                errors = [f"empty answer (finish_reason={ch.get('finish_reason')!r})"]
            else:
                answer = ip.extract_json(text)
                # 4g (owner, 2026-12-10): "PATCH" is accepted as an evidence id. The frozen prompt says "patch lines
                # are in the PATCH"; GPT-6.2 Sol cites it, GPT-5.6 Sol (4b) never did. Prompt and all other checks unchanged.
                errors, behaviors = ip.validate(answer, x["ids"] | {"PATCH"})
        att["errors"] = errors
        ok = bool(behaviors)
        n_ok += ok; n_fail += not ok
        ip.write_json(p, {
            "instance_id": iid, "step": ip.STEP, "status": "ok" if ok else "failed", "patch": kind,
            "model": job["model"], "reasoning": cfg["reasoning"], "sent_params": job["params"],
            "temperature": job["params"].get("temperature", "not supported by model"), "seed": job["params"].get("seed"),
            "max_tokens": job["max_tokens"], "prompt_version": version,
            "prompt_sha256": hashlib.sha256((system + "\n" + x["prompt"]).encode("utf-8")).hexdigest(),
            "saw": KINDS[kind]["saw"],
            "show_relevance_notes": cfg["show_relevance_notes"],
            "inputs_sha256": {q.name: hashlib.sha256(q.read_bytes()).hexdigest() for q in x["paths"]},
            "runs": [{"run_id": q["run_id"], "command_index": q["command_index"], "output_changed": q["output_changed"]}
                     for q in x["pairs"]],
            "attempts": prev + [att], "behaviors": behaviors,
            "unresolved_behavior_questions": (answer or {}).get("unresolved_behavior_questions") if ok else None})
    print(f"{name}: {n_ok} ok, {n_fail} failed (submit again to retry them); cut off at max_tokens {n_cut}; "
          f"batch usage {b.get('usage')}")


def model_guard(job):
    _, cfg, _, _, _, _ = setup()
    if job["model"] != cfg["model"]:
        raise SystemExit(f"job {job['job']} used {job['model']}, but the configured model is now {cfg['model']}; "
                         "not writing its answers into the behavior files (they would mix models). "
                         "Use 'status' to see its usage and cost.")


def collect(a):
    job = load_job(a.job)
    model_guard(job)
    b = http("GET", f"{API}/{job['batch_id']}")
    if b.get("status") != "completed" or not b.get("results"):
        raise SystemExit(f"batch not ready: status {b.get('status')}")
    ip.write_json(JOBS / f"{a.job}_results.json", b)
    write_results(a.job, job, b)


def recheck(a):
    job = load_job(a.job)
    model_guard(job)
    f = JOBS / f"{a.job}_results.json"
    if not f.exists():
        raise SystemExit(f"no saved batch response {f}; run collect first")
    write_results(a.job, job, ip.read_json(f))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    s.add_argument("--ids", nargs="+"); s.add_argument("--name"); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--patch", choices=list(KINDS), default="gold")
    for n in ("status", "collect", "recheck"):
        sub.add_parser(n).add_argument("--job", required=True)
    a = p.parse_args()
    {"submit": submit, "status": status, "collect": collect, "recheck": recheck}[a.cmd](a)


if __name__ == "__main__":
    main()
