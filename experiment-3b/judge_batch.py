"""Experiment 3b, Stage B Step 2 (B0): LLM #2 judges every hypothesis of the 48 instances, via OpenRouter's Batch API.

Same judge as Experiment 3 except the model: experiment-3/stage_b/judge_hypotheses_direct.py imported unchanged
(frozen judge-direct-v1, sha256 checked; one call per hypothesis; it sees
the issue, that hypothesis (description, preserved_behavior, distinguishing scenario), LLM #1's behaviors and the
before/after code, never p_i or other hypotheses; same answer checks: SATISFIED/VIOLATED, VIOLATED must cite a
contradicting behavior or valid code lines). Only the transport differs, and max_tokens (8,000 here; Experiment 3:
32,000; its largest judge answer was ~4,100 tokens).
MODEL: openai/gpt-6.1-sol (owner, 2026-11-16, for cost: half the price of Experiment 3's openai/gpt-5.6-sol).
This changes the step that sets q_i, so Experiment 3 vs 3b differences in R mix hypotheses, lambda and judge.

    python experiment-3b/judge_batch.py submit --batch 00 01 02 --dry-run
    python experiment-3b/judge_batch.py submit --batch 00 01 02
    python experiment-3b/judge_batch.py status  --job <job-name>
    python experiment-3b/judge_batch.py collect --job <job-name>
    python experiment-3b/judge_batch.py recheck --job <job-name>

Reads experiment-3b/outputs/stage_a/<id>/ (instance.json, hypotheses_initial.json) and
experiment-3b/outputs/stage_b/<id>/ (patch_static_context.json, patch_behaviors.json); writes
experiment-3b/outputs/stage_b/<id>/hypothesis_judgments_no_obligations.json in Experiment 3's format.
submit sends only hypotheses without a valid judgment (so running it again retries failures); instances whose
patch_behaviors.json is not "ok" are skipped. Job records: experiment-3b/outputs/batch_jobs/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

EXP3B = Path(__file__).resolve().parent
ROOT = EXP3B.parent
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_b"))
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))
sys.path.insert(0, str(ROOT / "experiment-5" / "dataset" / "hypotheses"))
import common  # noqa: E402
import common_b  # noqa: E402

common.OUT_A = EXP3B / "outputs" / "stage_a"
common_b.OUT_B = EXP3B / "outputs" / "stage_b"
import judge_hypotheses_direct as jd  # noqa: E402  (Experiment 3 judge, unchanged)
from infer_patch_behaviors import format_snippets  # noqa: E402
from llm import request_params  # noqa: E402
from intent_comparison.transport import extract_json  # noqa: E402
from batch_generate import http, API  # noqa: E402

BATCHES = EXP3B / "exp_population" / "batches"
JOBS = EXP3B / "outputs" / "batch_jobs"
JUDGE_MODEL = "openai/gpt-6.1-sol"          # Experiment 3: openai/gpt-5.6-sol (owner's change, 2026-11-16)
PRICE = {"openai/gpt-6.1-sol": (2e-6, 10e-6), "openai/gpt-5.6-sol": (4e-6, 20e-6)}   # list price (in, out) per token
OUT_NAME = "hypothesis_judgments_no_obligations.json"


def setup():
    top = common.load_config("stage_b")
    cfg = dict(top["judge"], model=JUDGE_MODEL)
    version, system, template = common_b.load_prompt_file(jd.PROMPT_NAME)
    sha = hashlib.sha256((common_b.PROMPTS / jd.PROMPT_NAME).read_bytes()).hexdigest()
    if sha != cfg["frozen_prompt_sha256"] or version != cfg["frozen_prompt_version"]:
        raise SystemExit(f"prompt {jd.PROMPT_NAME} is not the frozen {cfg['frozen_prompt_version']}; not running")
    return top, cfg, version, system, template


def ids_from(args) -> list[str]:
    if getattr(args, "ids", None):
        return list(args.ids)
    names = args.batch or sorted(p.stem.replace("batch_", "") for p in BATCHES.glob("batch_*.txt"))
    return [i for b in names for i in (BATCHES / f"batch_{b}.txt").read_text().split()]


def inputs(iid, template):
    d = common_b.b_dir(iid)
    beh = common.read_json(d / "patch_behaviors.json")
    hyps = common.read_json(common.instance_dir(iid) / "hypotheses_initial.json")["hypotheses"]
    ctx = common.read_json(d / "patch_static_context.json")
    issue = common.read_json(common.instance_dir(iid) / "instance.json")["problem_statement"]
    text = json.dumps({"behaviors": beh.get("behaviors"),
                       "unresolved_behavior_questions": beh.get("unresolved_behavior_questions")},
                      indent=1, ensure_ascii=False)
    prompts = {h["id"]: (template.replace("{ISSUE}", issue).replace("{HYPOTHESIS}", jd.format_hypothesis(h))
                         .replace("{BEHAVIORS}", text).replace("{SNIPPETS}", format_snippets(ctx))) for h in hyps}
    return d, beh, hyps, ctx, prompts


def done_ids(d) -> set:
    p = d / OUT_NAME
    if not p.exists():
        return set()
    return {j["hypothesis_id"] for j in common.read_json(p).get("judgments", []) if j.get("judgment")}


def submit(args) -> None:
    top, cfg, version, system, template = setup()
    params = request_params(cfg["model"], cfg["reasoning"], args.max_tokens, None)
    requests, skipped = [], []
    for iid in ids_from(args):
        if not (common_b.b_dir(iid) / "patch_behaviors.json").exists():
            skipped.append(f"{iid} (no patch_behaviors.json)")
            continue
        d, beh, hyps, ctx, prompts = inputs(iid, template)
        if beh.get("status") != "ok":
            skipped.append(f"{iid} (behaviors {beh.get('status')})")
            continue
        done = done_ids(d)
        for h in hyps:
            if h["id"] in done:
                continue
            requests.append({"custom_id": f"{iid}--{h['id']}", "body": {
                "model": cfg["model"],
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompts[h["id"]]}],
                **params}})
    if skipped:
        print("skipped (patch_behaviors.json not ok; run B1 first):", ", ".join(skipped))
    if not requests:
        print("nothing to submit")
        return
    in_tok = sum(len(r["body"]["messages"][0]["content"]) + len(r["body"]["messages"][1]["content"])
                 for r in requests) // 4
    pin, pout = PRICE[cfg["model"]]
    hold = (in_tok * pin + len(requests) * args.max_tokens * pout) / 2
    job = args.name or f"judge_sol61_{time.strftime('%Y%m%d-%H%M%S')}"
    body = {"endpoint": "/v1/chat/completions", "model": cfg["model"], "requests": requests}
    print(f"job {job}: {len(requests)} hypothesis judgments, model {cfg['model']}, prompt {version}, params {params}")
    print(f"input ~{in_tok} tokens; body {len(json.dumps(body).encode('utf-8')) / 1e6:.1f} MB; OpenRouter-style hold "
          f"estimate (half list price, every answer at {args.max_tokens}): ~${hold:.2f}")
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
        "custom_ids": [r["custom_id"] for r in requests], "submit_response": resp})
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
    iids = list(dict.fromkeys(c.split("--")[0] for c in job["custom_ids"]))
    max_ct, n_ok, n_fail = 0, 0, 0
    for iid in iids:
        d, beh, hyps, ctx, prompts = inputs(iid, template)
        ids = {x["id"] for x in beh["behaviors"]}
        prev = {j["hypothesis_id"]: j for j in common.read_json(d / OUT_NAME).get("judgments", [])} \
            if (d / OUT_NAME).exists() else {}
        judgments = []
        for h in hyps:
            cid = f"{iid}--{h['id']}"
            old = prev.get(h["id"], {"hypothesis_id": h["id"], "attempts": []})
            if cid not in job["custom_ids"]:
                judgments.append(old)
                continue
            attempts = [a for a in old.get("attempts", []) if a.get("batch_id") != job["batch_id"]]
            att = {"attempt": len(attempts) + 1, "via": "batch", "batch_id": job["batch_id"], "job": job_name}
            r, answer = by_id.get(cid), None
            if r is None:
                att["errors"] = ["no result for this request in the batch"]
            elif r.get("error"):
                att["errors"] = [f"batch error: {r['error']}"]
            else:
                body = (r.get("response") or {}).get("body") or {}
                choice = (body.get("choices") or [{}])[0]
                usage = body.get("usage") or {}
                max_ct = max(max_ct, usage.get("completion_tokens") or 0)
                answer = extract_json((choice.get("message") or {}).get("content") or "")
                errors = jd.validate(answer, ids, ctx)
                att.update(finish_reason=choice.get("finish_reason"), served_model=body.get("model"),
                           usage=usage, errors=errors)
                if errors:
                    answer = None
            j = {"hypothesis_id": h["id"], "attempts": attempts + [att],
                 "prompt_sha256": hashlib.sha256((system + "\n" + prompts[h["id"]]).encode()).hexdigest()}
            if answer:
                j.update(judgment=answer["judgment"], q_i=jd.LABELS[answer["judgment"]],
                         supporting_behavior_ids=answer.get("supporting_behavior_ids") or [],
                         contradicting_behavior_ids=answer.get("contradicting_behavior_ids") or [],
                         code_references=answer.get("code_references") or [], reason=answer["reason"])
            else:
                j.update(judgment=None, q_i=None)
            judgments.append(j)
        rec = {"instance_id": iid, "patch_id": "openhands", "variant": "no_obligations", "step": jd.STEP,
               "status": "ok" if all(j.get("judgment") for j in judgments) else "failed",
               "model": cfg["model"], "reasoning": cfg["reasoning"], "sent_params": job["params"],
               "prompt_version": version, "intent_weights_shown": False, "via": "batch",
               "max_tokens": job["max_tokens"], "judgments": judgments}
        common.write_json(d / OUT_NAME, rec)
        n_ok += rec["status"] == "ok"
        n_fail += rec["status"] != "ok"
        print(f"{iid:32} {rec['status']}  " + ", ".join(f"{j['hypothesis_id']} {(j.get('judgment') or 'NONE')[0]}"
                                                       for j in judgments))
    print(f"{job_name}: {n_ok} instances complete, {n_fail} with missing judgments (run submit again); "
          f"largest answer {max_ct} of {job['max_tokens']} tokens; batch usage {b.get('usage')}")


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
    s.add_argument("--max-tokens", type=int, default=8000)
    s.add_argument("--name")
    s.add_argument("--dry-run", action="store_true")
    for name in ("status", "collect", "recheck"):
        c = sub.add_parser(name)
        c.add_argument("--job", required=True)
    args = p.parse_args()
    {"submit": submit, "status": status, "collect": collect, "recheck": recheck}[args.cmd](args)


if __name__ == "__main__":
    main()
