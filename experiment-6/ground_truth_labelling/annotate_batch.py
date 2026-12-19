"""Experiment 6: drift labels (y) for batches 11-15, sent through OpenRouter's Batch API.

Copy of experiment-3b/ground_truth_labelling/annotate_batch.py. Changes: the instances are read from
experiment-6/exp_population/batches/batch_11-15.txt (group = batch name), and the command lines below.
Batches 00-10 keep their experiment-4b labels (exp_population/labels_batches_00-10.csv).

Experiment 3b's description, unchanged in substance:

Same annotator as Experiment 2 (prompt gt-annotate-v1, definitions.md, 4 reference examples, input
bundles, answer checks, repair rule): experiment-2/ground_truth_labelling/{build_inputs,build_prompt,
annotate}.py are imported unchanged. Two things differ:
  - candidate patches come from PatchDiff's copy of the OpenHands run (all_preds.jsonl); the local
    OpenHands logs/ folder does not have most of the 22 instances;
  - the transport: one asynchronous batch instead of one call at a time (Experiment 5 pattern).

    python experiment-6/ground_truth_labelling/annotate_batch.py prepare
    python experiment-6/ground_truth_labelling/annotate_batch.py submit --dry-run [--model-tag opus]
    python experiment-6/ground_truth_labelling/annotate_batch.py submit [--model-tag opus]
    python experiment-6/ground_truth_labelling/annotate_batch.py status  --job <job-name>
    python experiment-6/ground_truth_labelling/annotate_batch.py collect --job <job-name>
    python experiment-6/ground_truth_labelling/annotate_batch.py recheck --job <job-name>

prepare  writes candidate_patches/<id>/patch.diff (from all_preds.jsonl) and inputs/<id>.json (Experiment 2's
         build rule, unchanged), copies the 4 reference-example bundles from Experiment 2, prints prompt sizes.
         No API call.
submit   one request per instance and run that has no valid record yet: a normal request if the run has no
         record, the Experiment 2 repair request (one only) if its record is invalid and not yet repaired.
         Saves a job record in batch_jobs/<job>.json. --dry-run prints counts and estimates, sends nothing.
status   batch status and request counts.
collect  when completed: checks each answer (same structural and quote checks as Experiment 2), writes
         llm_runs/<id>/run<k>.json, and llm_labels.csv for instances with all runs.
recheck  same as collect from the saved raw batch response (batch_jobs/<job>_results.json); no API call.
Instances: experiment-6/exp_population/batches/batch_11.txt ... batch_15.txt (or --ids).
--model-tag picks the annotator model (astra = Experiment 1/2 annotator, default; opus = second annotator,
added 2026-11-16). Each model has its own llm_runs/<tag>/ and llm_labels_<tag>.csv.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
EXP2 = ROOT / "experiment-2" / "ground_truth_labelling"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(EXP2))
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))

import build_inputs  # noqa: E402  (Experiment 2, unchanged)
import build_prompt  # noqa: E402  (Experiment 2, unchanged: definitions.md and prompt gt-annotate-v1)
import annotate as a2  # noqa: E402  (Experiment 2 checks and summary, unchanged)
from intent_comparison.transport import extract_json  # noqa: E402
from llm import request_params  # noqa: E402  (Experiment 3 rule: send only what the model supports)

API = "https://openrouter.ai/api/v1/batches"
ALL_PREDS = (ROOT / "patchdiff_extracted" / "PatchDiff" / "data" / "tool_results"
             / "20241029_OpenHands-CodeAct-2.1-sonnet-20241022_verified" / "all_preds.jsonl")
PATCHES = HERE / "candidate_patches"
INPUTS = HERE / "inputs"
RUNS_ROOT = HERE / "llm_runs"
JOBS = HERE / "batch_jobs"
MANIFEST = HERE / "run_manifest.json"
POP = EXP / "exp_population"
GROUPS = {f"batch_{b}": POP / "batches" / f"batch_{b}.txt" for b in range(11, 17)}   # batches 11-16 (version 3)
MODELS = {"astra": "openai/gpt-6-astra",          # Experiment 1/2 annotator
          "opus": "anthropic/claude-opus-5.5"}    # second annotator (owner, 2026-11-16)
PRICE = {"astra": (10e-6, 50e-6), "opus": (4e-6, 20e-6)}   # list price per token (in, out), for the estimate
REASONING = "high"                      # as in Experiment 2's run_manifest.json


def labels_csv(tag: str) -> Path:
    return HERE / f"llm_labels_{tag}.csv"

# Experiment 2's modules read these paths; point them at this folder.
build_inputs.LOGS = PATCHES             # build() reads LOGS/<id>/patch.diff
build_inputs.OUT = INPUTS
build_prompt.INPUTS = INPUTS


def group_of() -> dict[str, str]:
    out = {}
    for g, f in GROUPS.items():
        for i in f.read_text(encoding="utf-8").split():
            out[i] = g
    return out


def instance_ids(args) -> list[str]:
    return list(args.ids) if getattr(args, "ids", None) else list(group_of())


def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")


def http(method: str, url: str, body: dict | None = None) -> dict:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{method} {url} -> HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:2000]}")


# --------------------------------------------------------------------------- prepare

def prepare(args) -> None:
    ids = instance_ids(args)
    preds = {}
    with ALL_PREDS.open(encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            preds[d["instance_id"]] = d["model_patch"]
    meta = {}
    with build_inputs.DATASET.open(encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            meta[d["instance_id"]] = d
    INPUTS.mkdir(parents=True, exist_ok=True)
    for ex in build_prompt.EXAMPLES:      # reference examples: Experiment 2's bundles, copied unchanged
        shutil.copyfile(EXP2 / "inputs" / f"{ex}.json", INPUTS / f"{ex}.json")
    for iid in ids:
        if not preds.get(iid):
            raise SystemExit(f"{iid}: no patch in {ALL_PREDS.name}")
        p = PATCHES / iid / "patch.diff"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(preds[iid], encoding="utf-8")
        bundle = build_inputs.build(iid, meta)
        write_json(INPUTS / f"{iid}.json", bundle)
        msgs = build_prompt.build_messages(iid)
        chars = sum(len(m["content"]) for m in msgs)
        print(f"{iid:32} patch {len(preds[iid]):>9} chars  prompt ~{chars // 4:>8} tokens  "
              f"context blocks {len(bundle['base_context']):2}  dropped {len(bundle['dropped_scratch_files'])}"
              f"  notes {len(bundle['notes'])}")


# --------------------------------------------------------------------------- submit

def run_path(tag: str, iid: str, run: int) -> Path:
    return RUNS_ROOT / tag / iid / f"run{run}.json"


def submit(args) -> None:
    ids = instance_ids(args)
    tag, model = args.model_tag, MODELS[args.model_tag]
    params = request_params(model, REASONING, args.max_tokens, None)
    requests, kinds, biggest = [], {"new": 0, "repair": 0}, 0
    for iid in ids:
        if not (INPUTS / f"{iid}.json").exists():
            raise SystemExit(f"{iid}: no input bundle; run prepare first")
        msgs = build_prompt.build_messages(iid)
        system, user = msgs[0]["content"], msgs[1]["content"]
        for run in range(1, args.runs + 1):
            p = run_path(tag, iid, run)
            rec = read_json(p) if p.exists() else None
            if rec and rec.get("valid"):
                continue
            if rec and rec.get("repaired"):
                continue                                   # Experiment 2 rule: one repair only
            if rec:                                        # invalid, not yet repaired -> repair request
                prev = rec.get("raw_text") or json.dumps(rec.get("answer"))
                content = (user + "\n\n# Your previous answer\n\n" + prev
                           + "\n\n# Problems with it\n\n" + "\n".join(f"- {e}" for e in rec["errors"])
                           + "\n\nReturn the corrected JSON object only. Keep your judgement "
                             "unless a problem above requires changing it.")
                cid, kinds["repair"] = f"{iid}--run{run}--repair", kinds["repair"] + 1
            else:
                content, cid = user, f"{iid}--run{run}"
                kinds["new"] += 1
            biggest = max(biggest, (len(system) + len(content)) // 4)
            requests.append({"custom_id": cid, "body": {
                "model": model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
                **params}})
    if not requests:
        print("nothing to submit: every run has a valid record (or has used its one repair)")
        return
    if biggest > args.max_input_tokens:
        raise SystemExit(f"largest prompt ~{biggest} tokens is over --max-input-tokens {args.max_input_tokens}; "
                         "check prepare's sizes")
    in_tok = sum(sum(len(m["content"]) for m in r["body"]["messages"]) // 4 for r in requests)
    pin, pout = PRICE[tag]
    hold = in_tok * pin + len(requests) * args.max_tokens * pout
    job = args.name or f"{tag}_{time.strftime('%Y%m%d-%H%M%S')}"
    body = {"endpoint": "/v1/chat/completions", "model": model, "requests": requests}
    print(f"job {job}: {len(requests)} requests ({kinds['new']} new, {kinds['repair']} repair) for "
          f"{len(ids)} instances x {args.runs} runs; model {model}; params {params}")
    print(f"input ~{in_tok} tokens (largest prompt ~{biggest}); body "
          f"{len(json.dumps(body).encode('utf-8')) / 1e6:.1f} MB")
    print(f"upper bound at list price (${pin * 1e6:g}/M in, ${pout * 1e6:g}/M out, every answer using the full {args.max_tokens}): "
          f"~${hold:.2f}. OpenRouter holds an estimate like this until the batch finishes; check the key's "
          f"free limit first.")
    if args.dry_run:
        first = json.loads(json.dumps(requests[0]))
        first["body"]["messages"][1]["content"] = first["body"]["messages"][1]["content"][:300] + " ..."
        first["body"]["messages"][0]["content"] = first["body"]["messages"][0]["content"][:200] + " ..."
        print(json.dumps(first, indent=1)[:2500])
        print("--dry-run: nothing sent")
        return
    JOBS.mkdir(parents=True, exist_ok=True)
    if (JOBS / f"{job}.json").exists():
        raise SystemExit(f"job record {job} already exists")
    resp = http("POST", API, body)
    write_json(JOBS / f"{job}.json", {
        "job": job, "batch_id": resp.get("id"), "status_at_submit": resp.get("status"),
        "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model_tag": tag, "model": model, "reasoning": REASONING,
        "params": params, "max_tokens": args.max_tokens, "runs": args.runs,
        "prompt_version": build_prompt.PROMPT_VERSION,
        "definitions_sha256": hashlib.sha256((EXP2 / "definitions.md").read_bytes()).hexdigest()[:16],
        "context_rule": build_inputs.CONTEXT_RULE, "patch_source": str(ALL_PREDS.relative_to(ROOT)),
        "custom_ids": [r["custom_id"] for r in requests], "submit_response": resp})
    print(f"submitted: batch id {resp.get('id')}, status {resp.get('status')}; job record {JOBS / (job + '.json')}")


# --------------------------------------------------------------------------- status / collect

def load_job(name: str) -> dict:
    p = JOBS / f"{name}.json"
    if not p.exists():
        raise SystemExit(f"no job record {p}")
    return read_json(p)


def status(args) -> None:
    job = load_job(args.job)
    b = http("GET", f"{API}/{job['batch_id']}")
    print(f"{args.job}: {b.get('status')}  counts {b.get('request_counts')}  usage {b.get('usage')}"
          f"  results {'ready' if b.get('results') else 'not yet'}")
    if b.get("error"):
        print("error:", b["error"])


def write_results(job_name: str, job: dict, b: dict) -> None:
    tag = job.get("model_tag") or next(t for t, m in MODELS.items() if m == job["model"])
    LABELS_CSV = labels_csv(tag)
    by_id = {r.get("custom_id"): r for r in b["results"]}
    groups = group_of()
    touched, max_ct, cut = set(), 0, 0
    for cid in job["custom_ids"]:
        parts = cid.split("--")
        iid, run, is_repair = parts[0], int(parts[1][3:]), len(parts) == 3
        r = by_id.get(cid)
        text, errors, answer, extra = "", [], None, {}
        if r is None:
            errors = ["no result for this request in the batch"]
        elif r.get("error"):
            errors = [f"batch error: {r['error']}"]
        else:
            body = (r.get("response") or {}).get("body") or {}
            choice = (body.get("choices") or [{}])[0]
            text = (choice.get("message") or {}).get("content") or ""
            extra = {"finish_reason": choice.get("finish_reason"), "served_model": body.get("model"),
                     "usage": body.get("usage")}
            cut += choice.get("finish_reason") == "length"
            max_ct = max(max_ct, (body.get("usage") or {}).get("completion_tokens") or 0)
            answer = extract_json(text) if text.strip() else None
            errors = a2.structural_errors(answer)
            if not text.strip():
                errors = [f"empty answer (finish_reason={choice.get('finish_reason')!r})"]
        msgs = build_prompt.build_messages(iid)
        flags = a2.quote_flags(answer, build_prompt.load_bundle(iid)) if answer else []
        rec = {"instance_id": iid, "run": run, "model": job["model"], "reasoning": job["reasoning"],
               "max_tokens": job["max_tokens"], "sent_params": job["params"],
               "prompt_version": job["prompt_version"], "prompt_hash": build_prompt.prompt_hash(msgs),
               "via": "batch", "batch_id": job["batch_id"], "job": job_name, "group": groups.get(iid, ""),
               "repaired": is_repair, "valid": not errors, "errors": errors, "quote_flags": flags,
               "label": a2.normalise_label(answer.get("label")) if answer else None,
               "answer": answer, "raw_text": text if not answer else None,
               "examples_used": list(build_prompt.EXAMPLES),
               "created": dt.datetime.now().isoformat(timespec="seconds"), **extra}
        write_json(run_path(tag, iid, run), rec)
        touched.add(iid)
        conf = (answer or {}).get("confidence")
        print(f"{iid:32} run{run}{' (repair)' if is_repair else '':9}  label {str(rec['label']):12} "
              f"conf {str(conf):6} quotes-flagged {len(flags)}  {'ok' if rec['valid'] else 'INVALID ' + '; '.join(errors)}")
    rows = {}
    for iid in sorted(touched):
        recs = [read_json(run_path(tag, iid, k)) for k in range(1, job["runs"] + 1) if run_path(tag, iid, k).exists()]
        if len(recs) == job["runs"]:
            row = a2.summarise(iid, recs, {})
            row["batch"], row["category"] = groups.get(iid, ""), ""
            rows[iid] = row
    if rows:
        existing = {}
        if LABELS_CSV.exists():
            with LABELS_CSV.open(encoding="utf-8") as fh:
                existing = {r["instance_id"]: r for r in csv.DictReader(fh)}
        existing.update(rows)
        with LABELS_CSV.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=a2.COLUMNS)
            w.writeheader()
            for iid in sorted(existing, key=lambda i: (existing[i].get("batch", ""), i)):
                w.writerow({c: existing[iid].get(c, "") for c in a2.COLUMNS})
        man = read_json(MANIFEST) if MANIFEST.exists() else {"invocations": []}
        man["invocations"].append({k: job[k] for k in ("job", "batch_id", "model", "reasoning", "params",
                                                       "max_tokens", "runs", "prompt_version",
                                                       "definitions_sha256", "context_rule", "patch_source")}
                                  | {"collected": dt.datetime.now().isoformat(timespec="seconds"),
                                     "instances": sorted(rows)})
        write_json(MANIFEST, man)
    print(f"{job_name}: {len(job['custom_ids'])} answers; cut off at max_tokens {cut}; largest answer {max_ct} "
          f"of {job['max_tokens']} tokens; {len(rows)} instance row(s) -> {LABELS_CSV.name}; "
          f"invalid runs can be repaired once with: submit; batch usage {b.get('usage')}")


def collect(args) -> None:
    job = load_job(args.job)
    b = http("GET", f"{API}/{job['batch_id']}")
    if b.get("status") != "completed" or not b.get("results"):
        raise SystemExit(f"batch not ready: status {b.get('status')}, results {'present' if b.get('results') else 'null'}")
    write_json(JOBS / f"{args.job}_results.json", b)
    write_results(args.job, job, b)


def recheck(args) -> None:
    job = load_job(args.job)
    f = JOBS / f"{args.job}_results.json"
    if not f.exists():
        raise SystemExit(f"no saved batch response {f}; run collect first")
    write_results(args.job, job, read_json(f))


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("--ids", nargs="+")
    s = sub.add_parser("submit")
    s.add_argument("--ids", nargs="+")
    s.add_argument("--runs", type=int, default=2, help="runs per instance (Experiment 2: 2)")
    s.add_argument("--max-tokens", type=int, default=32000, help="Experiment 2: 32000")
    s.add_argument("--max-input-tokens", type=int, default=100000, help="refuse prompts larger than this")
    s.add_argument("--model-tag", default="astra", choices=sorted(MODELS))
    s.add_argument("--name", help="job name (default <tag>_<time>)")
    s.add_argument("--dry-run", action="store_true")
    for name in ("status", "collect", "recheck"):
        c = sub.add_parser(name)
        c.add_argument("--job", required=True)
    args = p.parse_args()
    {"prepare": prepare, "submit": submit, "status": status, "collect": collect, "recheck": recheck}[args.cmd](args)


if __name__ == "__main__":
    main()
