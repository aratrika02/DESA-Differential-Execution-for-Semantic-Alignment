"""Experiment 3b, Stage A Step 1: cf-v6 hypotheses for all 48 instances through OpenRouter's Batch API.

Same generator as the Experiment 5 pilot: frozen prompt hypotheses-cf-v6 (sha256 checked), Opus 5.5, reasoning
high, the same answer checks (validate_cf) and JSON comma repair. experiment-5/dataset/hypotheses/
{generate_hypotheses,batch_generate}.py and experiment-5/dataset/config/hypotheses.yaml are used unchanged.
Only the paths differ, plus one added field (below).

    python experiment-3b/stage_a/generate_hypotheses_batch.py submit --dry-run
    python experiment-3b/stage_a/generate_hypotheses_batch.py submit
    python experiment-3b/stage_a/generate_hypotheses_batch.py status  --job <job-name>
    python experiment-3b/stage_a/generate_hypotheses_batch.py collect --job <job-name>
    python experiment-3b/stage_a/generate_hypotheses_batch.py recheck --job <job-name>

Instances: experiment-3b/exp_population/batches/batch_00 ... batch_10 (48), or --batch / --ids.
Issue text: experiment-3b/outputs/stage_a/<id>/instance.json (the 17 new), else
            experiment-3/outputs/stage_a/<id>/instance.json (Experiment 3's 31). Issue only, no gold patch.
Writes:     experiment-3b/outputs/stage_a/<id>/hypotheses_initial.json  (where Experiment 3's later steps read it)
            experiment-3b/outputs/batch_jobs/<job>.json and <job>_results.json
Added field: each hypothesis also gets "preserved_behavior" = its behavior.keeps list, because Experiment 3's
evidence scorer and judge read "preserved_behavior" (cf-v6 writes the keep list as behavior.keeps).
submit sends only instances without an "ok" result, so running it again after collect retries the failures.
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
sys.path.insert(0, str(ROOT / "experiment-5" / "dataset" / "hypotheses"))
import batch_generate as bg  # noqa: E402  (Experiment 5: setup(), http(), remove_trailing_commas())
import generate_hypotheses as g  # noqa: E402  (Experiment 5: validate_cf, build_user_prompt, STEP)
from llm import request_params  # noqa: E402  (Experiment 3 rule: send only what the model supports)
from intent_comparison.transport import extract_json  # noqa: E402

MODEL_TAG = "opus"
BATCHES = EXP3B / "exp_population" / "batches"
OUT_A = EXP3B / "outputs" / "stage_a"
EXP3_A = ROOT / "experiment-3" / "outputs" / "stage_a"
JOBS = EXP3B / "outputs" / "batch_jobs"


def ids_from(args) -> list[str]:
    if getattr(args, "ids", None):
        return list(args.ids)
    names = args.batch or sorted(p.stem.replace("batch_", "") for p in BATCHES.glob("batch_*.txt"))
    out = []
    for b in names:
        out += [l.strip() for l in (BATCHES / f"batch_{b}.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    return out


def issue_of(iid: str) -> str:
    own = OUT_A / iid / "instance.json"
    return g.read_json(own if own.exists() else EXP3_A / iid / "instance.json")["problem_statement"]


def out_path(iid: str) -> Path:
    return OUT_A / iid / "hypotheses_initial.json"


def submit(args) -> None:
    top, cfg, version, system, template, model = bg.setup(MODEL_TAG)     # frozen-prompt check inside
    params = request_params(model, cfg["reasoning"], args.max_tokens, cfg.get("seed"))
    ids = ids_from(args)
    todo = [i for i in ids if not (out_path(i).exists() and g.read_json(out_path(i)).get("status") == "ok")]
    if not todo:
        print("nothing to submit: every instance already has an ok result")
        return
    requests = [{"custom_id": iid, "body": {
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": g.build_user_prompt(template, issue_of(iid), cfg["max_hypotheses"])}],
        **params}} for iid in todo]
    job = args.name or f"hyp_{MODEL_TAG}_{time.strftime('%Y%m%d-%H%M%S')}"
    body = {"endpoint": "/v1/chat/completions", "model": model, "requests": requests}
    in_tok = sum(len(r["body"]["messages"][0]["content"]) + len(r["body"]["messages"][1]["content"]) for r in requests) // 4
    print(f"job {job}: {len(requests)} requests (of {len(ids)}), model {model}, prompt {version}, params {params}")
    print(f"input ~{in_tok} tokens; body {len(json.dumps(body).encode('utf-8')) / 1e6:.1f} MB; "
          f"Experiment 5 pilot cost ~$0.045 per instance -> ~${0.045 * len(requests):.2f}")
    if args.dry_run:
        first = json.loads(json.dumps(requests[0]))
        first["body"]["messages"][1]["content"] = first["body"]["messages"][1]["content"][-600:]
        first["body"]["messages"][0]["content"] = first["body"]["messages"][0]["content"][:200] + " ..."
        print(json.dumps(first, indent=1)[:2500])
        print("--dry-run: nothing sent")
        return
    JOBS.mkdir(parents=True, exist_ok=True)
    if (JOBS / f"{job}.json").exists():
        raise SystemExit(f"job record {job} already exists")
    resp = bg.http("POST", bg.API, body)
    g.write_json(JOBS / f"{job}.json", {
        "job": job, "batch_id": resp.get("id"), "status_at_submit": resp.get("status"),
        "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model_tag": MODEL_TAG, "model": model,
        "prompt_version": version, "prompt_file_sha256": cfg.get("frozen_prompt_sha256"),
        "params": params, "max_tokens": args.max_tokens, "instance_ids": todo, "submit_response": resp})
    print(f"submitted: batch id {resp.get('id')}, status {resp.get('status')}; job record {JOBS / (job + '.json')}")


def load_job(name: str) -> dict:
    p = JOBS / f"{name}.json"
    if not p.exists():
        raise SystemExit(f"no job record {p}")
    return g.read_json(p)


def status(args) -> None:
    job = load_job(args.job)
    b = bg.http("GET", f"{bg.API}/{job['batch_id']}")
    print(f"{args.job}: {b.get('status')}  counts {b.get('request_counts')}  usage {b.get('usage')}"
          f"  results {'ready' if b.get('results') else 'not yet'}")
    if b.get("error"):
        print("error:", b["error"])


def write_results(job_name: str, job: dict, b: dict) -> None:
    top, cfg, version, system, template, model = bg.setup(job["model_tag"])
    by_id = {r.get("custom_id"): r for r in b["results"]}
    ks, n_rep, n_cut, max_ct, warn_n = [], 0, 0, 0, 0
    for iid in job["instance_ids"]:
        p = out_path(iid)
        prev = g.read_json(p).get("attempts", []) if p.exists() else []
        prev = [a for a in prev if a.get("batch_id") != job["batch_id"]]
        r = by_id.get(iid)
        attempt = {"attempt": len(prev) + 1, "via": "batch", "batch_id": job["batch_id"], "job": job_name}
        answer, hyps, errors, warnings = None, [], [], []
        if r is None:
            errors = ["no result for this request in the batch"]
        elif r.get("error"):
            errors = [f"batch error: {r['error']}"]
        else:
            body = (r.get("response") or {}).get("body") or {}
            choice = (body.get("choices") or [{}])[0]
            text = (choice.get("message") or {}).get("content") or ""
            attempt.update(finish_reason=choice.get("finish_reason"), served_model=body.get("model"),
                           usage=body.get("usage"))
            if not text.strip():
                errors = [f"empty answer (finish_reason={choice.get('finish_reason')!r})"]
            else:
                answer = extract_json(text)
                if not isinstance(answer, dict):
                    fixed, k = bg.remove_trailing_commas(text)
                    repaired = extract_json(fixed) if k else None
                    if isinstance(repaired, dict):
                        answer = repaired
                        attempt["json_repair"] = f"removed {k} stray comma(s) before }} or ]"
                errors, warnings, hyps = g.validate_cf(answer, cfg)
        for h in hyps:   # Experiment 3's scorer and judge read "preserved_behavior"
            h["preserved_behavior"] = list((h.get("behavior") or {}).get("keeps") or [])
        attempt.update(errors=errors, warnings=warnings)
        prompt = g.build_user_prompt(template, issue_of(iid), cfg["max_hypotheses"])
        a = answer if hyps else {}
        g.write_json(p, {
            "instance_id": iid, "step": g.STEP, "status": "ok" if hyps else "failed",
            "model": job["model"], "reasoning": cfg["reasoning"], "sent_params": job["params"],
            "temperature": job["params"].get("temperature", "not supported by model"),
            "seed": job["params"].get("seed"), "max_tokens": job["max_tokens"], "prompt_version": version,
            "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest(),
            "attempts": prev + [attempt], "K": len(hyps),
            "priors_normalized": bool(hyps) and any(abs(h["prior"] - h["prior_raw"]) > 1e-12 for h in hyps),
            "explicit_requirements": a.get("explicit_requirements"),
            "observed_behavior": a.get("observed_behavior"), "expected_behavior": a.get("expected_behavior"),
            "causes": a.get("causes"), "fixes": a.get("fixes"), "hypotheses": hyps})
        if hyps:
            ks.append(len(hyps))
        n_rep += "json_repair" in attempt
        n_cut += attempt.get("finish_reason") == "length"
        warn_n += bool(warnings)
        max_ct = max(max_ct, (attempt.get("usage") or {}).get("completion_tokens") or 0)
        print(f"{iid:32} {'ok' if hyps else 'FAILED'}  K={len(hyps)}"
              + (f"  errors {errors}" if errors else "") + (f"  warnings {warnings}" if warnings else ""))
    failed = [i for i in job["instance_ids"] if g.read_json(out_path(i)).get("status") != "ok"]
    print(f"{job_name}: {len(ks)} ok, {len(failed)} failed (run submit again to retry them); "
          f"mean K {sum(ks) / max(len(ks), 1):.2f}, K=1: {ks.count(1)}; json repaired {n_rep}; "
          f"with warnings {warn_n}; cut off {n_cut}; largest answer {max_ct} of {job['max_tokens']} tokens; "
          f"batch usage {b.get('usage')}")


def collect(args) -> None:
    job = load_job(args.job)
    b = bg.http("GET", f"{bg.API}/{job['batch_id']}")
    if b.get("status") != "completed" or not b.get("results"):
        raise SystemExit(f"batch not ready: status {b.get('status')}, results {'present' if b.get('results') else 'null'}")
    g.write_json(JOBS / f"{args.job}_results.json", b)
    write_results(args.job, job, b)


def recheck(args) -> None:
    job = load_job(args.job)
    f = JOBS / f"{args.job}_results.json"
    if not f.exists():
        raise SystemExit(f"no saved batch response {f}; run collect first")
    write_results(args.job, job, g.read_json(f))


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    grp = s.add_mutually_exclusive_group()
    grp.add_argument("--batch", nargs="+", help="e.g. 00 07 (default: all batches)")
    grp.add_argument("--ids", nargs="+")
    s.add_argument("--max-tokens", type=int, default=16000, help="Experiment 5 pilot: 16000")
    s.add_argument("--name")
    s.add_argument("--dry-run", action="store_true")
    for name in ("status", "collect", "recheck"):
        c = sub.add_parser(name)
        c.add_argument("--job", required=True)
    args = p.parse_args()
    {"submit": submit, "status": status, "collect": collect, "recheck": recheck}[args.cmd](args)


if __name__ == "__main__":
    main()
