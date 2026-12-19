"""Final drift assessment.

  score  combine the intent and scope gaps into one drift score per instance
  eval   AUROC (95% CI) of drift vs. intent-only and scope-only, against labels

  python -m drift_scoring.cli score $(grep -v '^#' seeds/intent_scoring_eval.txt)
  python -m drift_scoring.cli eval
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from .score import W_INTENT, W_SCOPE, auroc, bootstrap_ci, drift_score

COLUMNS = ["instance_id", "drift", "drift_detectable", "dev_tests_fail", "status",
           "drift_score", "intent_gap", "scope_gap", "w_intent", "w_scope", "errors"]


def _read(path: Path, key: str) -> tuple[float | None, str | None]:
    if not path.exists():
        return None, f"missing {path}"
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec.get("status") != "ok" or rec.get(key) is None:
        return None, f"{path} not ok"
    return float(rec[key]), None


def cmd_score(args) -> int:
    labels = {}
    if args.labels.exists():
        with args.labels.open(encoding="utf-8") as handle:
            labels = {r["instance_id"]: r for r in csv.DictReader(handle)}
    rows, failed = [], False
    for iid in args.instance_id:
        intent, e1 = _read(args.root / "outputs" / "intent_scoring" / iid / "pair_scores.json",
                           "pair_disagreement")
        scope, e2 = _read(args.root / "outputs" / "scope_scoring" / iid / "scope_scores.json",
                          "scope_pair")
        errors = [e for e in (e1, e2) if e]
        rec = {"instance_id": iid, "status": "ok" if not errors else "invalid",
               "intent_gap": intent, "scope_gap": scope, "w_intent": W_INTENT, "w_scope": W_SCOPE,
               "drift_score": drift_score(intent, scope) if not errors else None,
               "errors": errors}
        out = args.root / "outputs" / "drift" / iid / "drift_score.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        label = labels.get(iid, {})
        rows.append({**{c: rec.get(c) for c in COLUMNS}, "drift": label.get("drift"),
                     "drift_detectable": label.get("drift_detectable"),
                     "dev_tests_fail": label.get("dev_tests_fail"), "errors": ";".join(errors)})
        if errors:
            failed = True
            print(f"{iid}: INVALID {'; '.join(errors)}", file=sys.stderr)
        else:
            print(f"{iid}: drift {rec['drift_score']:.3f}  (intent {intent:.3f}, scope {scope:.3f})")
    csv_path = args.root / "outputs" / "drift" / "drift_scores.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()}
                         for r in rows)
    print(f"wrote {len(rows)} row(s) -> {csv_path}")
    return 1 if failed else 0


def cmd_eval(args) -> int:
    path = args.root / "outputs" / "drift" / "drift_scores.csv"
    rows = [r for r in csv.DictReader(path.open(encoding="utf-8"))
            if r["status"] == "ok" and r["drift"] in ("yes", "no")]
    labels = [r["drift"] == "yes" for r in rows]
    print(f"{len(rows)} instances: {sum(labels)} drift, {len(labels) - sum(labels)} clean")
    for name, col in (("drift (final)", "drift_score"), ("intent only", "intent_gap"),
                      ("scope only", "scope_gap")):
        values = [float(r[col]) for r in rows]
        pos = [v for v, l in zip(values, labels) if l]
        neg = [v for v, l in zip(values, labels) if not l]
        lo, hi = bootstrap_ci(values, labels)
        print(f"  {name:<14} AUROC {auroc(pos, neg):.3f}  [{lo:.3f}, {hi:.3f}]")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="drift-scoring", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path("."))
    sub = parser.add_subparsers(dest="command", required=True)
    score = sub.add_parser("score", help="combine intent and scope gaps")
    score.add_argument("instance_id", nargs="+")
    score.add_argument("--labels", type=Path,
                       default=Path("graphical_analysis/intent_alignment_batches_00-08_clean.csv"))
    score.set_defaults(func=cmd_score)
    ev = sub.add_parser("eval", help="AUROC against the labels")
    ev.set_defaults(func=cmd_eval)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
