"""Experiment 1b, step 2: logprob scores from DeepSeek V4.1 Flash (reasoning off), K calls averaged.

Per question the score is P(No) / (P(Yes) + P(No)) at the answer token, averaged over K calls.
  (a) main      one overall question per instance              -> score_a
  (b) secondary one question per FIX/RULE/STATE/PRES item (AMB shown in (a) only) -> score_b = weighted mean

    python experiment-1/experiment_1b/score.py --dry-run django__django-14434   # print prompts, no calls
    python experiment-1/experiment_1b/score.py --role dev                         # batch_00
    python experiment-1/experiment_1b/score.py --role eval                        # batches 01-04
Every raw response is saved under runs/<instance>/; finished calls are reused unless --force.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prompts import PROMPT_VERSION, SYSTEM, prompt_a, prompt_b, scored_items  # noqa: E402

URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "deepseek/deepseek-v4.1-flash-1017"
PROVIDER = "Morph"
K = 5
TOP_LOGPROBS = 10
MAX_ATTEMPTS = 3          # per call, for answers without a usable Yes/No position
TRANSPORT_RETRIES = 6     # per attempt, for 429 / 402 in-flight / 5xx / network errors


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def request_body(user: str) -> dict:
    return {
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "max_tokens": 5, "temperature": 0,
        "logprobs": True, "top_logprobs": TOP_LOGPROBS,
        "reasoning": {"enabled": False},
        "provider": {"order": [PROVIDER], "allow_fallbacks": False, "require_parameters": True},
    }


def post(body: dict) -> dict:
    import requests
    headers = {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"}
    for i in range(TRANSPORT_RETRIES):
        try:
            r = requests.post(URL, headers=headers, json=body, timeout=180)
            d = r.json()
        except Exception as e:  # network / bad JSON
            wait, d = 10 * (i + 1), {"error": {"message": f"transport: {e}", "code": None}}
        else:
            code = (d.get("error") or {}).get("code")
            if "error" not in d:
                return d
            if code not in (429, 402, 500, 502, 503, 504):
                return d
            meta = (d["error"].get("metadata") or {})
            wait = int((meta.get("headers") or {}).get("Retry-After", 0) or 0) or 20 * (i + 1)
        print(f"      retry in {wait}s ({d['error'].get('code')}: {str(d['error'].get('message'))[:80]})")
        time.sleep(wait)
    return d


def parse(d: dict) -> dict | None:
    """Find the answer position and return P(Yes), P(No) and the score; None if unusable."""
    try:
        ch = d["choices"][0]
        toks = (ch.get("logprobs") or {}).get("content") or []
    except (KeyError, IndexError, TypeError):
        return None
    for i, t in enumerate(toks):
        alts = t.get("top_logprobs") or []
        p_yes = sum(math.exp(a["logprob"]) for a in alts if a["token"].strip().lower() == "yes")
        p_no = sum(math.exp(a["logprob"]) for a in alts if a["token"].strip().lower() == "no")
        if p_yes + p_no > 0.5:
            return {"position": i, "token": t["token"], "p_yes": p_yes, "p_no": p_no,
                    "score": p_no / (p_yes + p_no), "answer": ch["message"].get("content"),
                    "provider": d.get("provider")}
    return None


def run_question(outdir: Path, qid: str, user: str, force: bool) -> list[dict]:
    """K calls for one question; returns the parsed results that succeeded."""
    (outdir / f"{qid}.prompt.txt").write_text(f"[system]\n{SYSTEM}\n\n[user]\n{user}\n")
    results = []
    for k in range(1, K + 1):
        path = outdir / f"{qid}_k{k}.json"
        if path.exists() and not force:
            rec = json.loads(path.read_text())
            if rec.get("parsed"):
                results.append(rec["parsed"])
                continue
        rec = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            d = post(request_body(user))
            parsed = None if "error" in d else parse(d)
            rec = {"qid": qid, "k": k, "attempt": attempt, "model": MODEL, "provider_pinned": PROVIDER,
                   "prompt_version": PROMPT_VERSION, "prompt_sha256": sha(SYSTEM + "\n" + user),
                   "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "parsed": parsed, "response": d}
            if parsed:
                break
            print(f"      {qid} k{k} attempt {attempt}: no usable answer "
                  f"({str(d.get('error', {}).get('message', 'no Yes/No position'))[:80]})")
        path.write_text(json.dumps(rec, indent=1))
        if rec["parsed"]:
            results.append(rec["parsed"])
    return results


def summarise(results: list[dict]) -> tuple[float | None, float | None, int]:
    s = [r["score"] for r in results]
    if not s:
        return None, None, 0
    return statistics.mean(s), (statistics.pstdev(s) if len(s) > 1 else 0.0), len(s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instance_id", nargs="*", help="default: all built inputs for --role")
    ap.add_argument("--role", choices=["dev", "eval", "all"], default="all")
    ap.add_argument("--only", choices=["a", "b", "both"], default="both")
    ap.add_argument("--force", action="store_true", help="redo calls that already have a result")
    ap.add_argument("--dry-run", action="store_true", help="print prompts and a size estimate, no calls")
    args = ap.parse_args(argv)

    manifest = list(csv.DictReader((HERE / "inputs/manifest.csv").open()))
    ids = args.instance_id or [r["instance_id"] for r in manifest if r["status"] == "ok"
                               and (args.role == "all" or r["role"] == args.role)]
    if not args.dry_run and not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is not set", file=sys.stderr)
        return 1

    rows, item_rows, total_chars = [], [], 0
    for instance_id in ids:
        inp = json.loads((HERE / "inputs" / f"{instance_id}.json").read_text())
        qa = prompt_a(inp)
        qb = [(it, prompt_b(inp, it)) for it in scored_items(inp)]
        total_chars += K * (len(qa) + sum(len(p) for _, p in qb))
        if args.dry_run:
            print("=" * 80 + f"\n{instance_id}  ({inp['role']}, y={inp['y']}, {len(qb)} items)\n" + "=" * 80)
            print(f"[system]\n{SYSTEM}\n\n[user, score (a)]\n{qa}\n")
            print(f"[user, score (b), first of {len(qb)} items]\n{qb[0][1][-600:]}\n")
            continue
        outdir = HERE / "runs" / instance_id
        outdir.mkdir(parents=True, exist_ok=True)
        print(f"== {instance_id}  ({inp['role']}, {len(qb)} items)")
        row = {"instance_id": instance_id, "batch": inp["batch"], "role": inp["role"], "y": inp["y"],
               "score_a": "", "sd_a": "", "k_a": "", "score_b": "", "items_b": "", "k_b_min": "",
               "providers": ""}
        providers = set()
        if args.only in ("a", "both"):
            res = run_question(outdir, "a", qa, args.force)
            m, sd, n = summarise(res)
            providers |= {r["provider"] for r in res}
            row.update(score_a=f"{m:.4f}" if m is not None else "", sd_a=f"{sd:.4f}" if sd is not None else "",
                       k_a=n)
            print(f"   (a) score {row['score_a'] or '-'}  sd {row['sd_a'] or '-'}  k={n}  "
                  f"answers {[r['answer'] for r in res]}")
        if args.only in ("b", "both"):
            num = den = 0.0
            kmin = K
            for it, prompt in qb:
                res = run_question(outdir, f"b_{it['id']}", prompt, args.force)
                m, sd, n = summarise(res)
                providers |= {r["provider"] for r in res}
                kmin = min(kmin, n)
                item_rows.append({"instance_id": instance_id, "item": it["id"], "type": it["type"],
                                  "weight": it["weight"], "expects": it["expects"],
                                  "p_not_met": f"{m:.4f}" if m is not None else "",
                                  "sd": f"{sd:.4f}" if sd is not None else "", "k": n})
                if m is not None:
                    num += it["weight"] * m
                    den += it["weight"]
                print(f"   (b) {it['id']:<8} w={it['weight']}  P(not met) {m if m is None else round(m, 3)}  "
                      f"sd {sd if sd is None else round(sd, 3)}  k={n}")
            row.update(score_b=f"{num / den:.4f}" if den else "", items_b=len(qb), k_b_min=kmin)
            print(f"   (b) score {row['score_b'] or '-'}")
        row["providers"] = ";".join(sorted(p for p in providers if p))
        rows.append(row)

    if args.dry_run:
        print(f"\n{len(ids)} instance(s), about {total_chars / 4 / 1e6:.2f}M input tokens for K={K} "
              f"(chars/4 estimate), about ${total_chars / 4 / 1e6 * 0.035:.3f} at $0.035/M")
        return 0
    for name, new, key in (("scores.csv", rows, ("instance_id",)), ("items.csv", item_rows, ("instance_id", "item"))):
        path = HERE / name
        old = list(csv.DictReader(path.open())) if path.exists() else []
        if not new:
            continue
        done = {tuple(r[k] for k in key) for r in new}
        merged = [r for r in old if tuple(r[k] for k in key) not in done] + new
        if name == "scores.csv" and args.only != "both":   # keep the other score from an earlier run
            prev = {r["instance_id"]: r for r in old}
            other = ("score_b", "items_b", "k_b_min") if args.only == "a" else ("score_a", "sd_a", "k_a")
            for r in merged:
                if r in new and r["instance_id"] in prev:
                    for c in other:
                        r[c] = prev[r["instance_id"]].get(c, "")
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(new[0].keys()))
            w.writeheader()
            w.writerows(sorted(merged, key=lambda r: tuple(r[k] for k in key)))
        print(f"wrote {path.relative_to(HERE.parent.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
