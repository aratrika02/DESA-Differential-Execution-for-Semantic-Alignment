"""Experiment 3b, Stage A Step 3A: evidence scores r_ij for all 48 instances through OpenRouter's Batch API.

Same scorer as Experiment 3: experiment-3/stage_a/score_evidence.py imported unchanged (frozen prompt
evidence-v1, sha256 checked; Opus 5.5 from experiment-3/config/stage_a.yaml; same prompt building, evidence
splitting and answer checks: every (hypothesis, evidence) pair exactly once, score in -2..+2, justification for
every nonzero score; relevance notes and priors never shown). Only the transport differs (one batch), and
max_tokens (16,000 here; Experiment 3: 32,000; its largest scoring answer was ~2,600 tokens).

    python experiment-3b/stage_a/score_evidence_batch.py submit --dry-run
    python experiment-3b/stage_a/score_evidence_batch.py submit
    python experiment-3b/stage_a/score_evidence_batch.py status  --job <job-name>
    python experiment-3b/stage_a/score_evidence_batch.py collect --job <job-name>
    python experiment-3b/stage_a/score_evidence_batch.py recheck --job <job-name>

Reads/writes experiment-3b/outputs/stage_a/<id>/ (instance.json, hypotheses_initial.json, retrieved_evidence.json
-> evidence_scores.json, same format as Experiment 3, so update_probabilities.py reads it unchanged).
submit sends only instances whose evidence_scores.json is missing or not "ok" (so it also retries failures).
Job records: experiment-3b/outputs/batch_jobs/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

EXP3B = Path(__file__).resolve().parents[1]
ROOT = EXP3B.parent
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))
sys.path.insert(0, str(ROOT / "experiment-5" / "dataset" / "hypotheses"))
import common  # noqa: E402  (experiment-3/stage_a/common.py)

common.OUT_A = EXP3B / "outputs" / "stage_a"          # read and write 3b's instance folders
import score_evidence as se  # noqa: E402  (Experiment 3 scorer, unchanged)
from llm import request_params  # noqa: E402
from intent_comparison.transport import extract_json  # noqa: E402
from batch_generate import http, API  # noqa: E402  (Experiment 5 Batch API transport)

BATCHES = EXP3B / "exp_population" / "batches"
JOBS = EXP3B / "outputs" / "batch_jobs"


def setup():
    top = common.load_config()
    cfg = dict(top["evidence_scoring"])
    version, system, template = se.load_prompt()
    sha = hashlib.sha256(se.PROMPT_FILE.read_bytes()).hexdigest()
    if sha != cfg["frozen_prompt_sha256"] or version != cfg["frozen_prompt_version"]:
        raise SystemExit(f"prompt file is not the frozen {cfg['frozen_prompt_version']}; not running")
    return top, cfg, version, system, template


def ids_from(args) -> list[str]:
    if getattr(args, "ids", None):
        return list(args.ids)
    names = args.batch or sorted(p.stem.replace("batch_", "") for p in BATCHES.glob("batch_*.txt"))
    return [i for b in names for i in (BATCHES / f"batch_{b}.txt").read_text().split()]


def chunks_for(iid, cfg, template):
    d = common.instance_dir(iid)
    issue = common.read_json(d / "instance.json")["problem_statement"]
    hyps = common.read_json(d / "hypotheses_initial.json")["hypotheses"]
    retrieved = common.read_json(d / "retrieved_evidence.json")
    items = retrieved["evidence"]
    chunks = se.split_evidence(template, issue, hyps, items, cfg["show_relevance_notes"], cfg["max_prompt_chars"]) \
        if hyps and items else []
    return issue, hyps, retrieved, items, chunks


def submit(args) -> None:
    top, cfg, version, system, template = setup()
    params = request_params(cfg["model"], cfg["reasoning"], args.max_tokens, None)
    ids = ids_from(args)
    requests, todo = [], []
    for iid in ids:
        p = common.instance_dir(iid) / "evidence_scores.json"
        if p.exists() and common.read_json(p).get("status") == "ok":
            continue
        issue, hyps, retrieved, items, chunks = chunks_for(iid, cfg, template)
        if retrieved.get("pipeline_failure") or not hyps or not items:
            print(f"{iid}: not sent (pipeline failure, no hypotheses or no evidence)")
            continue
        todo.append(iid)
        for b, chunk in enumerate(chunks, 1):
            prompt = se.build_prompt(template, issue, hyps, chunk, cfg["show_relevance_notes"])
            requests.append({"custom_id": f"{iid}--b{b}", "body": {
                "model": cfg["model"],
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                **params}})
    if not requests:
        print("nothing to submit: every instance already has ok evidence scores")
        return
    in_tok = sum(len(r["body"]["messages"][0]["content"]) + len(r["body"]["messages"][1]["content"])
                 for r in requests) // 4
    job = args.name or f"evid_opus_{time.strftime('%Y%m%d-%H%M%S')}"
    body = {"endpoint": "/v1/chat/completions", "model": cfg["model"], "requests": requests}
    print(f"job {job}: {len(requests)} requests for {len(todo)} instances (of {len(ids)}), model {cfg['model']}, "
          f"prompt {version}, params {params}")
    print(f"input ~{in_tok} tokens; body {len(json.dumps(body).encode('utf-8')) / 1e6:.2f} MB; worst-case hold at "
          f"batch price (~$2/M in, $10/M out, every answer at {args.max_tokens}): "
          f"~${in_tok * 2e-6 + len(requests) * args.max_tokens * 10e-6:.2f}")
    if args.dry_run:
        first = json.loads(json.dumps(requests[0]))
        first["body"]["messages"][1]["content"] = first["body"]["messages"][1]["content"][:400] + " ..."
        first["body"]["messages"][0]["content"] = first["body"]["messages"][0]["content"][:200] + " ..."
        print(json.dumps(first, indent=1)[:2500])
        print("--dry-run: nothing sent")
        return
    JOBS.mkdir(parents=True, exist_ok=True)
    if (JOBS / f"{job}.json").exists():
        raise SystemExit(f"job record {job} already exists")
    resp = http("POST", API, body)
    common.write_json(JOBS / f"{job}.json", {
        "job": job, "batch_id": resp.get("id"), "status_at_submit": resp.get("status"),
        "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": cfg["model"], "reasoning": cfg["reasoning"],
        "prompt_version": version, "params": params, "max_tokens": args.max_tokens,
        "instance_ids": todo, "custom_ids": [r["custom_id"] for r in requests], "submit_response": resp})
    print(f"submitted: batch id {resp.get('id')}, status {resp.get('status')}; job record {JOBS / (job + '.json')}")


def load_job(name: str) -> dict:
    p = JOBS / f"{name}.json"
    if not p.exists():
        raise SystemExit(f"no job record {p}")
    return common.read_json(p)


def status(args) -> None:
    job = load_job(args.job)
    b = http("GET", f"{API}/{job['batch_id']}")
    print(f"{args.job}: {b.get('status')}  counts {b.get('request_counts')}  usage {b.get('usage')}"
          f"  results {'ready' if b.get('results') else 'not yet'}")
    if b.get("error"):
        print("error:", b["error"])


def write_results(job_name: str, job: dict, b: dict) -> None:
    top, cfg, version, system, template = setup()
    by_id = {r.get("custom_id"): r for r in b["results"]}
    n_ok, n_fail, max_ct = 0, 0, 0
    for iid in job["instance_ids"]:
        d = common.instance_dir(iid)
        out = d / "evidence_scores.json"
        prev = common.read_json(out) if out.exists() else {}
        issue, hyps, retrieved, items, chunks = chunks_for(iid, cfg, template)
        hyp_ids, ev_ids = [h["id"] for h in hyps], [e["evidence_id"] for e in items]
        record = {"instance_id": iid, "step": se.STEP, "model": cfg["model"], "reasoning": cfg["reasoning"],
                  "prompt_version": version, "show_relevance_notes": cfg["show_relevance_notes"],
                  "K": len(hyps), "M": len(items), "hypothesis_ids": hyp_ids, "evidence_ids": ev_ids,
                  "batches": [], "scores": [], "matrix": None, "sent_params": job["params"],
                  "via": "batch", "max_tokens": job["max_tokens"]}
        all_scores = {}
        for k, chunk in enumerate(chunks, 1):
            prompt = se.build_prompt(template, issue, hyps, chunk, cfg["show_relevance_notes"])
            chunk_ids = [e["evidence_id"] for e in chunk]
            old = [c for c in prev.get("batches", []) if c.get("batch") == k]
            attempts = [a for a in (old[0]["attempts"] if old else []) if a.get("batch_id") != job["batch_id"]]
            r = by_id.get(f"{iid}--b{k}")
            att = {"attempt": len(attempts) + 1, "via": "batch", "batch_id": job["batch_id"], "job": job_name}
            got = {}
            if r is None:
                att["errors"] = ["no result for this request in the batch"]
            elif r.get("error"):
                att["errors"] = [f"batch error: {r['error']}"]
            else:
                body = (r.get("response") or {}).get("body") or {}
                choice = (body.get("choices") or [{}])[0]
                text = (choice.get("message") or {}).get("content") or ""
                usage = body.get("usage") or {}
                max_ct = max(max_ct, usage.get("completion_tokens") or 0)
                errors, got = se.validate(extract_json(text), hyp_ids, chunk_ids)
                if errors:
                    got = {}
                att.update(finish_reason=choice.get("finish_reason"), served_model=body.get("model"),
                           usage=usage, errors=errors)
            record["batches"].append({"batch": k, "evidence_ids": chunk_ids, "attempts": attempts + [att],
                                      "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode()).hexdigest(),
                                      "ok": bool(got)})
            all_scores.update(got)
        ok = bool(record["batches"]) and all(c["ok"] for c in record["batches"])
        record["status"] = "ok" if ok else "failed"
        if ok:
            record["scores"] = [{"hypothesis_id": h, "evidence_id": e, "score": all_scores[(h, e)][0],
                                 "justification": all_scores[(h, e)][1]} for h in hyp_ids for e in ev_ids]
            record["matrix"] = [[all_scores[(h, e)][0] for e in ev_ids] for h in hyp_ids]
        common.write_json(out, record)
        n_ok += ok
        n_fail += not ok
        errs = [e for c in record["batches"] for e in c["attempts"][-1].get("errors", [])]
        print(f"{iid:32} {record['status']} (K={len(hyps)}, M={len(items)}"
              + (f", row sums {[sum(row) for row in record['matrix']]})" if ok else f")  errors {errs[:2]}"))
    print(f"{job_name}: {n_ok} ok, {n_fail} failed (run submit again to retry them); largest answer {max_ct} of "
          f"{job['max_tokens']} tokens; batch usage {b.get('usage')}")


def collect(args) -> None:
    job = load_job(args.job)
    b = http("GET", f"{API}/{job['batch_id']}")
    if b.get("status") != "completed" or not b.get("results"):
        raise SystemExit(f"batch not ready: status {b.get('status')}, results {'present' if b.get('results') else 'null'}")
    common.write_json(JOBS / f"{args.job}_results.json", b)
    write_results(args.job, job, b)


def recheck(args) -> None:
    job = load_job(args.job)
    f = JOBS / f"{args.job}_results.json"
    if not f.exists():
        raise SystemExit(f"no saved batch response {f}; run collect first")
    write_results(args.job, job, common.read_json(f))


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    grp = s.add_mutually_exclusive_group()
    grp.add_argument("--batch", nargs="+")
    grp.add_argument("--ids", nargs="+")
    s.add_argument("--max-tokens", type=int, default=16000)
    s.add_argument("--name")
    s.add_argument("--dry-run", action="store_true")
    for name in ("status", "collect", "recheck"):
        c = sub.add_parser(name)
        c.add_argument("--job", required=True)
    args = p.parse_args()
    {"submit": submit, "status": status, "collect": collect, "recheck": recheck}[args.cmd](args)


if __name__ == "__main__":
    main()
