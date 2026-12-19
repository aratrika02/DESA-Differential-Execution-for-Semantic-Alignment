"""Hide-and-recover test for the evidence auditor (offline evaluation; the auditor never sees patches).

For each listed run, the chosen evidence items are removed from the agent's evidence, the auditor runs on
the rest, and we check whether its additions recover each hidden item. "Natural" targets are content the
agent saw but never recorded (e.g. 12663's Query.output_field), given as strings that must all appear in
one addition.

  recoverable  the hidden content is among the auditor's candidates at all (else the item is not counted
               against the LLM: its lines never appeared in a tool result the agent saw)
  recovered    additions cover >= 50% of the hidden item's lines (or >= 10 of them)

The hidden items were chosen by hand, using the gold and candidate patches, as evidence a spec writer
needs (gold / candidate locations, overrides, callers, runtime consequences, documented contracts).

  python -m code_analysis.auditor_eval [--holdout code_analysis/eval/auditor_holdout.json] [--model ...]
"""
import argparse
import json
import time
from pathlib import Path

from code_analysis.auditor import (NUM_RE, ROOT, PKG, _norm_set, audit, load_cfg, load_inst, run_dir,
                                   tool_results, build_candidates)


def item_lines(e):
    if e.get("file") and e.get("start_line"):
        return {(e["file"], n) for n in range(int(e["start_line"]), int(e["end_line"]) + 1)}, None
    return None, _norm_set(str(e.get("content", "")))


def cand_lines(c):
    return {(c["file"], n) for n in c.get("line_numbers") or []}, _norm_set(c.get("content", c.get("text", "")))


def overlap(hidden, pieces) -> bool:
    fl, tl = item_lines(hidden)
    if fl is not None:
        got = set()
        for p in pieces:
            got |= cand_lines(p)[0] & fl
        if not got:                          # file lines may also have been seen as numbered text in output
            texts = set()
            for p in pieces:
                texts |= cand_lines(p)[1]
            hid_text = _norm_set(str(hidden.get("content", "")))
            return bool(hid_text) and len(hid_text & texts) >= max(1, 0.5 * len(hid_text))
        return len(got) >= 0.5 * len(fl) or len(got) >= 10
    texts = set()
    for p in pieces:
        texts |= cand_lines(p)[1]
    return bool(tl) and len(tl & texts) >= max(1, 0.5 * len(tl))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", default=str(PKG / "eval" / "auditor_holdout.json"))
    ap.add_argument("--config")
    ap.add_argument("--model")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    spec = json.loads(Path(a.holdout).read_text(encoding="utf-8"))
    rows, total_cost = [], 0.0
    for case in spec["cases"]:
        iid, run = case["instance_id"], case["run"]
        rdir = run_dir(cfg, iid, run)
        evidence = json.loads((rdir / "evidence.json").read_text(encoding="utf-8"))["evidence"]
        hide = {h["id"]: h for h in case.get("hide", [])}
        hidden = [e for e in evidence if e["id"] in hide]
        kept = [e for e in evidence if e["id"] not in hide]
        res = audit(rdir, load_inst(cfg, iid), cfg, a.model, evidence_override=kept)
        total_cost += res["llm_totals"]["cost_usd"]
        cands, adds = res["candidates"], res["additions"]
        for e in hidden:
            rows.append({"instance_id": iid, "target": e["id"], "what": hide[e["id"]]["what"],
                         "recoverable": overlap(e, cands), "recovered": overlap(e, adds),
                         "recovered_high": overlap(e, [x for x in adds if x.get("importance") == "high"])})
        for nat in case.get("natural", []):
            def has(p):
                t = p.get("content", p.get("text", ""))
                return all(s in t for s in nat["must_contain"])
            rows.append({"instance_id": iid, "target": "natural", "what": nat["what"],
                         "recoverable": any(has(c) for c in cands), "recovered": any(has(x) for x in adds),
                         "recovered_high": any(has(x) for x in adds if x.get("importance") == "high")})
        print(f"{iid}: hid {len(hidden)}, {len(cands)} candidates, {len(adds)} added "
              f"({sum(1 for x in adds if x.get('importance') == 'high')} high), "
              f"{len(res['undecided'])} undecided, ${res['llm_totals']['cost_usd']:.4f}")
        case["_result"] = {"candidates": len(cands), "additions": adds, "undecided": res["undecided"],
                           "errors": res["errors"], "decisions": {c["id"]: c.get("decision") for c in cands},
                           "llm_totals": res["llm_totals"]}
    rec = [r for r in rows if r["recoverable"]]
    print("\ntarget                          recoverable  recovered  what")
    for r in rows:
        print(f"{r['instance_id'][:22]:22s} {r['target']:8s} {str(r['recoverable']):11s}  {str(r['recovered']):9s}  {r['what']}")
    print(f"\nrecall (recovered / recoverable): {sum(r['recovered'] for r in rec)}/{len(rec)}   "
          f"by high-importance additions only: {sum(r['recovered_high'] for r in rec)}/{len(rec)}   "
          f"not recoverable: {len(rows) - len(rec)}   total cost ${total_cost:.4f}")
    out = ROOT / "outputs" / "code_analysis" / "auditor_eval"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"holdout_{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps({"rows": rows, "cases": spec["cases"], "total_cost": total_cost}, indent=2,
                               default=str), encoding="utf-8")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
