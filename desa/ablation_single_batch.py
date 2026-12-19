"""V-single generation through OpenRouter's Batch API (batch pricing). Same prompt, model and settings as the
normal path (desa.ablation_single.build_prompt / OpenRouterClient.request_params); writes the same suite.json.
Results come back asynchronously (24 h window); nothing is cached in cache/ (each submit is billed).

  python -m desa.ablation_single_batch submit desa/analysis/sample30_dev.txt   # skips ids that already have a suite
  python -m desa.ablation_single_batch status [BATCH_ID]                       # default: the last submitted
  python -m desa.ablation_single_batch collect [BATCH_ID] [--wait]             # writes the suites when completed
Then the sandbox runs: bash desa/analysis/run_single.sh desa/analysis/sample30_dev.txt  (skips generation)
Batch records: desa_out/ablation_single/_batches/<batch_id>.json. The API key is read from OPENROUTER_API_KEY and
never printed or stored.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

from desa.ablation_single import OUT, build_prompt, write_suite
from desa.generate import ROOT, load_cfg
from fault_localization.llm import OpenRouterClient

BASES = ["https://openrouter.ai/api/v1/batches", "https://openrouter.ai/api/beta/batches"]   # docs show both
REC = OUT / "_batches"
FINAL = {"completed", "failed", "expired", "cancelled"}


def http(method, url, body=None):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit("OPENROUTER_API_KEY is not set")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")[:2000]
        try:
            return e.code, json.loads(txt)
        except ValueError:
            return e.code, {"raw": txt}


def submit(ids_file, force=False):
    cfg = load_cfg()
    ids = [x for x in open(ids_file).read().split() if x]
    todo = [i for i in ids if force or not (OUT / i / "suite.json").exists()]
    if not todo:
        print("nothing to submit: every id already has a suite")
        return
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    requests, metas, rc0 = [], {}, None
    for iid in todo:
        msgs, rc, meta = build_prompt(cfg, iid)
        rc0 = rc0 or rc
        params = client.request_params(rc, json_mode=True)
        params.pop("provider", None)                    # top level only in the Batch API
        requests.append({"custom_id": iid, "body": {"messages": msgs, **params}})
        metas[iid] = {"prompt_sha256": meta["prompt_sha256"]}
    body = {"endpoint": "/v1/chat/completions", "model": rc0.model, "completion_window": "24h"}
    if rc0.provider:
        body["provider"] = rc0.provider
    body["requests"] = requests                         # must come after the other fields
    for base in BASES:
        code, resp = http("POST", base, body)
        if code != 404:
            break
    if code not in (200, 201, 202):
        sys.exit(f"submit failed: HTTP {code}: {json.dumps(resp)[:1500]}")
    bid = resp["id"]
    REC.mkdir(parents=True, exist_ok=True)
    (REC / f"{bid}.json").write_text(json.dumps({
        "batch_id": bid, "base": base, "submitted": time.strftime("%Y-%m-%d %H:%M:%S"), "ids_file": ids_file,
        "ids": todo, "model": rc0.model, "params": {k: v for k, v in requests[0]["body"].items() if k != "messages"},
        "prompts": metas, "submit_response": resp}, indent=1), encoding="utf-8")
    (REC / "last.txt").write_text(bid)
    print(f"submitted {len(todo)} requests as batch {bid} (status {resp.get('status')}); "
          f"check: python -m desa.ablation_single_batch status")


def record(bid=None):
    bid = bid or (REC / "last.txt").read_text().strip()
    return json.loads((REC / f"{bid}.json").read_text())


def fetch(rec):
    code, b = http("GET", f"{rec['base']}/{rec['batch_id']}")
    if code != 200:
        sys.exit(f"status failed: HTTP {code}: {json.dumps(b)[:1500]}")
    return b


def status(bid=None):
    rec = record(bid)
    b = fetch(rec)
    counts = b.get("request_counts") or {}
    print(f"batch {rec['batch_id']}: {b.get('status')}  {json.dumps(counts) if counts else ''}"
          f"  expires {b.get('expires_at', '?')}")
    return rec, b


def collect(bid=None, wait=False):
    rec, b = status(bid)
    while wait and b.get("status") not in FINAL:
        time.sleep(60)
        rec, b = status(bid)
    if b.get("status") != "completed":
        print("not completed yet" if b.get("status") not in FINAL else f"batch ended as {b.get('status')}: nothing written")
        return
    cfg = load_cfg()
    got = {r["custom_id"]: r for r in b.get("results") or []}
    for iid in rec["ids"]:
        r = got.get(iid)
        _, rc, meta = build_prompt(cfg, iid)
        if meta["prompt_sha256"] != rec["prompts"][iid]["prompt_sha256"]:
            print(f"{iid}: WARNING the prompt file changed since submit")
        if r is None:
            write_suite(iid, "", ["no result in the batch"], meta, rec["model"], {}, via=f"batch {rec['batch_id']}")
            continue
        if r.get("error"):
            write_suite(iid, "", [f"batch error: {json.dumps(r['error'])[:1500]}"], meta, rec["model"], {},
                        via=f"batch {rec['batch_id']}")
            continue
        body = (r.get("response") or {}).get("body") or {}
        ch = (body.get("choices") or [{}])[0]
        text = ((ch.get("message") or {}).get("content")) or ""
        errs = [] if text else [f"empty answer (finish_reason {ch.get('finish_reason')})"]
        if ch.get("finish_reason") == "length":
            errs.append("answer cut at max_tokens (finish_reason=length)")
        u = body.get("usage") or {}
        tot = {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
               "cost_usd": u.get("cost"), "served_model": body.get("model"), "provider": body.get("provider")}
        write_suite(iid, text, errs, meta, rec["model"], tot, via=f"batch {rec['batch_id']}")
    rec["collected"] = time.strftime("%Y-%m-%d %H:%M:%S")
    rec["batch_usage"] = b.get("usage")
    (REC / f"{rec['batch_id']}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print(f"batch cost (OpenRouter usage.cost): {(b.get('usage') or {}).get('cost')}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit"); s.add_argument("ids_file"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("status"); s.add_argument("batch_id", nargs="?")
    s = sub.add_parser("collect"); s.add_argument("batch_id", nargs="?"); s.add_argument("--wait", action="store_true")
    a = ap.parse_args()
    if a.cmd == "submit":
        submit(a.ids_file, a.force)
    elif a.cmd == "status":
        status(a.batch_id)
    else:
        collect(a.batch_id, a.wait)


if __name__ == "__main__":
    main()
