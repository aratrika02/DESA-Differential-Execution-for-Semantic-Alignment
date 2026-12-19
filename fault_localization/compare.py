"""Compare localization outputs with the gold patch and the candidate patch (evaluation only).

Per instance, four location sets (functions/methods, as file::Class::method or file::function):
  gold       functions the gold patch edits                (SWE-bench `patch`, code only)
  candidate  functions the candidate patch edits           (OpenHands patch.diff; new files at the
                                                            repo root, e.g. reproduce.py, dropped as in SDSL)
  agent      the localizer's conclusion, and conclusion + top-3 context ("agent_union")
  baseline   the no-LLM name lookup (baseline.json): top-k ranked list ("baseline") and every
             match ("baseline_all")
Scored:
  agent / agent_union / baseline / candidate  vs gold       file match, func hit, recall, precision, match
  agent / agent_union / baseline              vs candidate  func hit, recall (did it reach what the candidate edited?)
Gold and candidate patches are read here only; neither the agent nor the baseline ever sees them.

  python -m fault_localization.compare --ids django__django-14434 ...
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List

from .eval_gold import gold_locations, load_patches, score

ROOT = Path(__file__).resolve().parent.parent


def drop_root_new_files(patch: str) -> str:
    """Remove diff blocks that create a new file at the repository root (scratch scripts)."""
    blocks, cur = [], []
    for line in patch.splitlines(keepends=True):
        if line.startswith("diff --git ") and cur:
            blocks.append("".join(cur))
            cur = []
        cur.append(line)
    if cur:
        blocks.append("".join(cur))
    keep = []
    for b in blocks:
        first = b.splitlines()[0] if b else ""
        path = first.split(" b/")[-1].strip() if " b/" in first else ""
        if "new file mode" in b and "/" not in path:
            continue
        keep.append(b)
    return "".join(keep)


def as_locs(funcs: List[str]) -> List[dict]:
    out = []
    for u in funcs:
        p = u.split("::")
        if len(p) == 3:
            out.append({"file_path": p[0], "class_name": p[1], "method_name": p[2]})
        elif len(p) == 2:
            out.append({"file_path": p[0], "class_name": "", "method_name": p[1]})
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="fault_localization.compare")
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--dataset", default="cache/dataset/swe_bench_verified.jsonl")
    ap.add_argument("--work", default="work")
    ap.add_argument("--candidate-logs", nargs="+",
                    default=["cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/logs",
                             "experiment-3b/ground_truth_labelling/candidate_patches"],
                    help="folders with <id>/patch.diff, first match wins (the second: PatchDiff's copy of the same "
                         "OpenHands run, for instances missing from the local logs; see experiment-3b/README.md)")
    ap.add_argument("--runs", default="fault_loc_eval/runs")
    ap.add_argument("--out", default="fault_loc_eval/eval")
    a = ap.parse_args(argv)
    gold_p = load_patches(a.ids, ROOT / a.dataset)
    rows, details = [], {}
    for iid in a.ids:
        base = ROOT / a.work / iid / "base"
        gold = gold_locations(gold_p[iid], base)
        cpath = next((ROOT / d / iid / "patch.diff" for d in a.candidate_logs if (ROOT / d / iid / "patch.diff").exists()),
                     ROOT / a.candidate_logs[0] / iid / "patch.diff")
        cand = gold_locations(drop_root_new_files(cpath.read_text(encoding="utf-8")), base) if cpath.exists() else None
        run_dir = ROOT / a.runs / iid
        agent = json.loads((run_dir / "localization.json").read_text()) if (run_dir / "localization.json").exists() else None
        base_out = json.loads((run_dir / "baseline.json").read_text()) if (run_dir / "baseline.json").exists() else None
        preds: Dict[str, List[dict]] = {}
        if agent:
            preds["agent"] = agent.get("bug_locations") or []
            preds["agent_union"] = preds["agent"] + (agent.get("top_k_from_context") or [])
        if base_out:
            preds["baseline"] = base_out.get("bug_locations") or []
            preds["baseline_all"] = base_out.get("all_matches") or []
        if cand:
            preds["candidate"] = as_locs(cand["functions"])
        d = {"gold": gold, "candidate": cand,
             "agent_stop": agent.get("stop_reason") if agent else None,
             "agent_source": agent.get("bug_locations_source") if agent else None}
        for name, locs in preds.items():
            s = score(gold, locs)
            d[f"{name}_vs_gold"] = s
            rows.append({"instance_id": iid, "predictor": name, "target": "gold", **{k: v for k, v in s.items() if k != "matched_funcs"}})
            if cand and name != "candidate":
                sc = score(cand, locs)
                d[f"{name}_vs_candidate"] = sc
                rows.append({"instance_id": iid, "predictor": name, "target": "candidate",
                             **{k: v for k, v in sc.items() if k != "matched_funcs"}})
        details[iid] = d
        g, c = set(gold["functions"]), set(cand["functions"]) if cand else set()
        print(f"\n{iid}  (agent stop: {d['agent_stop']}, source: {d['agent_source']})")
        print(f"  gold:      {sorted(g)}")
        print(f"  candidate: {sorted(c)}  -> same as gold: {c == g}, overlap: {sorted(c & g)}")
        for name in ("agent", "agent_union", "baseline", "baseline_all"):
            if name in preds:
                sg, sc = d.get(f"{name}_vs_gold"), d.get(f"{name}_vs_candidate")
                line = (f"  {name:12} n_funcs={sg['n_pred_funcs']:<3} vs gold: hit={sg['func_hit']} "
                        f"recall={sg['func_recall']} prec={sg['func_precision']}")
                if sc:
                    line += f" | vs candidate: hit={sc['func_hit']} recall={sc['func_recall']}"
                print(line)
    if not rows:
        return
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "compare_details.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(out / "compare.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print("\nSummary (functions/methods)")
    print(f"{'predictor':12} {'target':10} {'n':>3} {'hit':>5} {'recall':>7} {'prec':>6} {'match':>6}")
    for name in ("agent", "agent_union", "baseline", "baseline_all", "candidate"):
        for tgt in ("gold", "candidate"):
            sub = [r for r in rows if r["predictor"] == name and r["target"] == tgt and r["func_hit"] is not None]
            if not sub:
                continue
            n = len(sub)
            print(f"{name:12} {tgt:10} {n:>3} {sum(r['func_hit'] for r in sub):>3}/{n:<1} "
                  f"{sum(r['func_recall'] for r in sub) / n:>7.2f} {sum(r['func_precision'] for r in sub) / n:>6.2f} "
                  f"{sum(bool(r['func_match']) for r in sub):>4}/{n}")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
