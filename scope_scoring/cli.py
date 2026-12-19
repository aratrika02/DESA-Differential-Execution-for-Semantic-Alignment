"""Scope analysis Stage 4 (scoring): a continuous scope-misalignment score per instance.

Runs after Stage 3a (the two scope summaries). J makes the model calls (GLM 5.3,
both orders); D and the score step make none.

  units       list the units both patches are scored on (+ the D scores); no model call
  prompt      print the J prompt for one order; no model call
  judge       J: score every unit for both patches, in both orders (GLM 5.3)
  show        per-unit J scores and reasons, both orders
  score       compute scope_pair (main), D and the baselines
  table       write the scores (plus hand labels) as a CSV

Typical use:
  python -m scope_scoring.cli judge django__django-11265 sphinx-doc__sphinx-8035
  python -m scope_scoring.cli show  django__django-11265
  python -m scope_scoring.cli score django__django-11265 sphinx-doc__sphinx-8035
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from .units import ARMS, build_units

DEFAULT_MODEL = "z-ai/glm-5.3"
COLUMNS = ["instance_id", "drift", "drift_detectable", "dev_tests_fail", "status",
           "scope_pair", "scope_max_diff", "scope_gold", "scope_cand", "scope_gap",
           "order_gap_mean", "units_total", "d_pair", "d_max_diff", "judge_abs_mean",
           "judge_flag", "judge_verdict", "rule_extra_diff", "rule_cov_diff", "flags", "errors"]


def load_summaries(root: Path, instance_id: str) -> tuple[dict, dict]:
    scope = root / "outputs" / "scope" / instance_id
    summaries = {}
    for arm in ARMS:
        path = scope / arm / "scope_summary.json"
        if not path.exists():
            raise FileNotFoundError(f"{instance_id}: no {arm} scope_summary.json; run Stage 3 "
                                    "(python -m scope_analysis.cli stage3) first")
        summaries[arm] = json.loads(path.read_text(encoding="utf-8"))
    issue = summaries["gold"]["issue"]
    if summaries["candidate"]["issue"] != issue:
        raise ValueError(f"{instance_id}: the two summaries disagree about the issue scope")
    return issue, {arm: summaries[arm]["patch"] for arm in ARMS}


def out_dir(root: Path, instance_id: str) -> Path:
    return root / "outputs" / "scope_scoring" / instance_id


def pair_path(root: Path, instance_id: str, variant: str | None, kind: str = "pair") -> Path:
    return out_dir(root, instance_id) / (f"{kind}_{variant}.json" if variant else f"{kind}.json")


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_units(args) -> int:
    from .deterministic import score_units
    for instance_id in args.instance_id:
        issue, patches = load_summaries(args.root, instance_id)
        units = build_units(issue, patches)
        d = {r["id"]: r for r in score_units(issue, patches, units)["units"]}
        print(f"== {instance_id}: {len(units)} unit(s)")
        for u in units:
            refs = "  ".join(f"{arm[0].upper()}:{','.join(u['refs'][arm]) or '-'}" for arm in ARMS)
            print(f"  {u['id']:<4} {u['kind']:<11} w{u['weight']}  D g{d[u['id']]['gold']:.2f} "
                  f"c{d[u['id']]['candidate']:.2f}  {refs:<24} {u['label'][:70]}")
        extra = d["IN-SCOPE-EXTRA"]
        print(f"  IN-SCOPE-EXTRA (D only)  g{extra['gold']:.2f} c{extra['candidate']:.2f}")
    return 0


def cmd_prompt(args) -> int:
    from .prompt import PAIR_SYSTEM, build_pair_prompt
    issue, patches = load_summaries(args.root, args.instance_id)
    order = tuple(args.order.split("-"))
    print(PAIR_SYSTEM + "\n\n=====\n\n"
          + build_pair_prompt(issue, patches, build_units(issue, patches), order))
    return 0


def cmd_judge(args) -> int:
    from scope_analysis.stage1.llm import LLMSettings

    from .firewall import ScoringFirewall
    from .judge import judge_pair
    root = args.root.resolve()
    failed = False
    for instance_id in args.instance_id:
        settings = LLMSettings(model=args.model, reasoning_effort=args.reasoning,
                               max_tokens=args.max_tokens,
                               cache_dir=root / "cache" / "scope_scoring" / "llm",
                               force=args.force)
        try:
            with ScoringFirewall(root, instance_id) as firewall:
                issue, patches = load_summaries(root, instance_id)
                units = build_units(issue, patches)
                judged = judge_pair(issue, patches, units, settings, variant=args.variant or "")
                judged.update(instance_id=instance_id, variant=args.variant,
                              firewall=firewall.report())
                _write(pair_path(root, instance_id, args.variant), judged)
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            print(f"{instance_id}: {exc}", file=sys.stderr)
            failed = True
            continue
        runs = ", ".join(f"{r['order']['A']}-first {'ok' if r['valid'] else 'INVALID'}"
                         f"{' (repaired)' if r['repaired'] else ''}"
                         f"{' (retried)' if r['retried'] else ''}" for r in judged["runs"])
        print(f"{instance_id}: {judged['status']}, {len(units)} units; {runs}")
        if judged["status"] == "invalid":
            failed = True
            for r in judged["runs"]:
                print("   " + "; ".join(r["errors"][:5]), file=sys.stderr)
    return 1 if failed else 0


def cmd_show(args) -> int:
    for instance_id in args.instance_id:
        path = pair_path(args.root, instance_id, args.variant)
        if not path.exists():
            print(f"{instance_id}: no J result at {path}", file=sys.stderr)
            continue
        judged = json.loads(path.read_text(encoding="utf-8"))
        print(f"== {instance_id}  ({judged['status']})")
        runs = [r for r in judged["runs"] if r["valid"]]
        for u in judged["units"]:
            s = judged["scores"].get(u["id"], {})
            refs = "  ".join(f"{arm[0].upper()}:{','.join(u['refs'][arm]) or '-'}" for arm in ARMS)
            print(f"{u['id']:<4} {u['kind']:<11} {u['label'][:70]}   [{refs}]")
            if s:
                print(f"     avg  gold {s['gold']:.2f}  cand {s['candidate']:.2f}"
                      + (f"   order gap {s['order_gap']:.2f}" if s.get("order_gap") else ""))
            if args.reasons:
                for r in runs:
                    side_of = {arm: side for side, arm in r["order"].items()}
                    entry = r["result"]["units"][u["id"]]
                    first = r["order"]["A"]
                    for arm in ARMS:
                        e = entry[side_of[arm]]
                        print(f"     {first}-first {arm:<9} {e['score']:.2f}  {e['reason']}")
        for r in judged["runs"]:
            for o in r["result"].get("overrides", []) if r["valid"] else []:
                print(f"   override ({r['order']['A']}-first): {o}")
        print()
    return 0


def cmd_score(args) -> int:
    from .deterministic import score_units
    from .score import compute
    failed = False
    for instance_id in args.instance_id:
        path = pair_path(args.root, instance_id, args.variant)
        if not path.exists():
            print(f"{instance_id}: no J result at {path}; run judge first", file=sys.stderr)
            failed = True
            continue
        judged = json.loads(path.read_text(encoding="utf-8"))
        issue, patches = load_summaries(args.root, instance_id)
        units = build_units(issue, patches)
        if [u["id"] for u in units] != [u["id"] for u in judged["units"]] or \
                [u["key"] for u in units] != [u["key"] for u in judged["units"]]:
            print(f"{instance_id}: the summaries changed since J ran; re-run judge", file=sys.stderr)
            failed = True
            continue
        d = score_units(issue, patches, units)
        align_path = args.root / "outputs" / "scope" / instance_id / "scope_alignment.json"
        alignment = json.loads(align_path.read_text(encoding="utf-8")) if align_path.exists() else None
        result = compute(judged, d, alignment)
        _write(pair_path(args.root, instance_id, args.variant, "scope_scores"),
               {"instance_id": instance_id, "variant": args.variant, **result})
        if result["status"] != "ok":
            failed = True
            print(f"{instance_id}: INVALID {'; '.join(result['errors'][:3])}", file=sys.stderr)
            continue
        print(f"{instance_id}: scope_pair {result['scope_pair']:.3f}  max {result['scope_max_diff']:.2f}"
              f"  gold {result['scope_gold']:.2f} cand {result['scope_cand']:.2f}"
              f"  | D {result['d_pair']:.3f}  | stage3 {result['judge_verdict']}"
              + (f"  [{', '.join(result['flags'])}]" if result["flags"] else ""))
    return 1 if failed else 0


def cmd_table(args) -> int:
    labels = {}
    if args.labels and args.labels.exists():
        with args.labels.open(encoding="utf-8") as handle:
            labels = {row["instance_id"]: row for row in csv.DictReader(handle)}
    rows, missing = [], []
    for instance_id in args.instance_id:
        path = pair_path(args.root, instance_id, args.variant, "scope_scores")
        if not path.exists():
            missing.append(instance_id)
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        label = labels.get(instance_id, {})
        row = {c: record.get(c) for c in COLUMNS}
        row.update(instance_id=instance_id, drift=label.get("drift"),
                   drift_detectable=label.get("drift_detectable"),
                   dev_tests_fail=label.get("dev_tests_fail"),
                   flags=";".join(record.get("flags", [])),
                   errors=";".join(record.get("errors", [])))
        rows.append({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} row(s) -> {args.csv}")
    if missing:
        print("no scope scores for: " + ", ".join(missing), file=sys.stderr)
    return 1 if missing else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="scope-scoring", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path("."), help="the SDSL folder")
    sub = parser.add_subparsers(dest="command", required=True)

    units = sub.add_parser("units", help="list the units (+ D scores); no model call")
    units.add_argument("instance_id", nargs="+")
    units.set_defaults(func=cmd_units)

    prompt = sub.add_parser("prompt", help="print the J prompt; no model call")
    prompt.add_argument("instance_id")
    prompt.add_argument("--order", default="gold-candidate",
                        choices=["gold-candidate", "candidate-gold"])
    prompt.set_defaults(func=cmd_prompt)

    judge = sub.add_parser("judge", help="J: score every unit, both orders")
    judge.add_argument("instance_id", nargs="+")
    judge.add_argument("--model", default=DEFAULT_MODEL)
    judge.add_argument("--reasoning", default="high")
    judge.add_argument("--max-tokens", type=int, default=65536)
    judge.add_argument("--variant", help="cache variant for a repeat run, e.g. run2")
    judge.add_argument("--force", action="store_true", help="ignore the model cache")
    judge.set_defaults(func=cmd_judge)

    show = sub.add_parser("show", help="per-unit J scores")
    show.add_argument("instance_id", nargs="+")
    show.add_argument("--variant")
    show.add_argument("--reasons", action="store_true", help="print each order's reasons")
    show.set_defaults(func=cmd_show)

    score = sub.add_parser("score", help="compute scope_pair, D and the baselines")
    score.add_argument("instance_id", nargs="+")
    score.add_argument("--variant")
    score.set_defaults(func=cmd_score)

    table = sub.add_parser("table", help="write the scores (plus hand labels) as a CSV")
    table.add_argument("instance_id", nargs="+")
    table.add_argument("--variant")
    table.add_argument("--labels", type=Path,
                       default=Path("graphical_analysis/intent_alignment_batches_00-08_clean.csv"))
    table.add_argument("--csv", type=Path, default=Path("outputs/scope_scoring/scope_scores.csv"))
    table.set_defaults(func=cmd_table)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
