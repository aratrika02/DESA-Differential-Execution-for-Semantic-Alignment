"""Intent scoring CLI.

    python -m intent_scoring.cli prompt-spec pydata__xarray-6461
    python -m intent_scoring.cli spec pydata__xarray-6461 django__django-14434
    python -m intent_scoring.cli show-spec pydata__xarray-6461 django__django-14434
    python -m intent_scoring.cli prompt-grade pydata__xarray-6461 A
    python -m intent_scoring.cli grade pydata__xarray-6461
    python -m intent_scoring.cli show-grade pydata__xarray-6461

`spec` sees only the problem statement: no hints, packs, intents or key.json.
`grade` sees the problem statement, the checklist and ONE arm's intent per call;
it never reads key.json. `score` (Step 5) is the first step that reads key.json.

    python -m intent_scoring.cli score pydata__xarray-6461
    python -m intent_scoring.cli table $(grep -v '^#' seeds/intent_scoring_eval.txt)
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from pathlib import Path

from intent_comparison.issues import IssueNotFound, load_issue
from intent_comparison.transport import call_openrouter

import csv

from .grade import build_grade
from .pairwise import build_pair, compute_pair
from .pairwise_prompt import build_pair_prompt
from .score import compute
from .grade_prompt import build_grade_prompt
from .prompt import SPEC_VERSION, build_spec_prompt
from .spec import Reply, build_spec

DEFAULT_MODEL = "z-ai/glm-5.3"
DEFAULT_ISSUES = Path("cache/intent_comparison/swe_bench_verified_issues.jsonl")


def spec_path(outputs: Path, instance_id: str, variant: str | None, invalid: bool = False) -> Path:
    stem = "invalid_spec" if invalid else "intent_spec"
    suffix = f"_{variant}" if variant else ""
    return outputs / "intent_scoring" / instance_id / f"{stem}{suffix}.json"


def _retire(path: Path) -> None:
    """Move an older result aside so a rerun can never look like the old one."""
    if not path.exists():
        return
    retired_dir = path.parent / "superseded"
    retired_dir.mkdir(parents=True, exist_ok=True)
    target = retired_dir / f"{path.stem}_{path.stat().st_mtime_ns}{path.suffix}"
    path.replace(target)


def _problem_statement(args, instance_id: str) -> str:
    # Only the problem statement leaves the cache; hints are never read.
    return load_issue(instance_id, args.issues, require_hints=False)["problem_statement"]


def make_complete(args):
    def complete(prompt: str, *, system: str, variant: str | None,
                 prompt_version: str = SPEC_VERSION) -> Reply:
        response = call_openrouter(
            prompt, system=system, model=args.model, reasoning_effort=args.reasoning,
            prompt_version=prompt_version, cache_dir=args.cache,
            max_tokens=args.max_tokens, force=args.force, variant=variant,
        )
        return Reply(response.text, response.cached, response.seconds)
    return complete


def cmd_prompt_spec(args) -> int:
    print(build_spec_prompt(_problem_statement(args, args.instance_id)))
    return 0


def cmd_spec(args) -> int:
    failed = False
    complete = make_complete(args)
    for instance_id in args.instance_id:
        try:
            record = build_spec(instance_id, _problem_statement(args, instance_id),
                                complete, variant=args.variant)
        except (RuntimeError, IssueNotFound) as exc:
            print(f"{instance_id}: {exc}", file=sys.stderr)
            failed = True
            continue
        record.update(model=args.model, reasoning_effort=args.reasoning)
        ok_path = spec_path(args.outputs, instance_id, args.variant)
        bad_path = spec_path(args.outputs, instance_id, args.variant, invalid=True)
        _retire(ok_path)
        _retire(bad_path)
        path = bad_path if record["status"] == "invalid" else ok_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        counts = " ".join(f"{k}={v}" for k, v in record["counts"].items() if v)
        cached = "cached" if record["responses"]["first"]["cached"] else \
            f"{record['responses']['first']['seconds']}s"
        notes = []
        if record["repair"]["used"]:
            notes.append("repaired")
        if record["dropped"]:
            notes.append(f"{len(record['dropped'])} dropped")
        if record.get("warnings"):
            notes.append(f"{len(record['warnings'])} settings warning(s)")
        note = f" ({', '.join(notes)})" if notes else ""
        if record["status"] == "invalid":
            failed = True
            print(f"{instance_id}: INVALID {'; '.join(record['errors'])} -> {path}",
                  file=sys.stderr)
        else:
            print(f"{instance_id}: {len(record['items'])} items [{counts}]{note} "
                  f"({cached}) -> {path}")
    return 1 if failed else 0


def cmd_show_spec(args) -> int:
    width = 96
    for instance_id in args.instance_id:
        path = spec_path(args.outputs, instance_id, args.variant)
        if not path.exists():
            print(f"{instance_id}: no checklist at {path}", file=sys.stderr)
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        print(f"== {instance_id}  ({record['prompt_version']}, {len(record['items'])} items)")
        for item in record["items"]:
            head = f"{item['id']:<8} w={item['weight']} {item['basis']:<8} {item['expects']:<7} "
            print(textwrap.fill(item["statement"], width, initial_indent=head,
                                subsequent_indent=" " * len(head)))
            print(textwrap.fill(f'quote: "{item["issue_quote"]}"', width,
                                initial_indent=" " * len(head),
                                subsequent_indent=" " * (len(head) + 2)))
            for option in item.get("options", []):
                print(textwrap.fill(f"- {option}", width, initial_indent=" " * len(head),
                                    subsequent_indent=" " * (len(head) + 2)))
        for state in record.get("option_states", []):
            mark = " (default)" if state.get("default") is True else ""
            print(f"SETTING  {state.get('state')!r}{mark} -> {state.get('covered_by')}")
        for warning in record.get("warnings", []):
            print(f"WARNING  {warning}")
        for entry in record["dropped"]:
            label = entry["item"].get("id", "?") if isinstance(entry["item"], dict) else "?"
            print(f"DROPPED  {label}: {'; '.join(entry['reasons'])}")
        print()
    return 0


# --- Step 3 / 4: grading ----------------------------------------------------

def _slug(model: str, reasoning: str | None) -> str:
    return model.replace("/", "_").replace(":", "_") + (f"_{reasoning}" if reasoning else "")


def load_spec(outputs: Path, instance_id: str, variant: str | None) -> dict:
    path = spec_path(outputs, instance_id, variant)
    if not path.exists():
        raise FileNotFoundError(f"{instance_id}: no checklist at {path}; run `spec` first")
    spec = json.loads(path.read_text(encoding="utf-8"))
    if spec.get("status") != "ok":
        raise ValueError(f"{instance_id}: checklist at {path} is not ok")
    return spec


def load_intent(args, instance_id: str, arm: str) -> str:
    path = (args.packs / instance_id /
            f"intent_{arm.lower()}_{_slug(args.intent_model, args.intent_reasoning)}.json")
    if not path.exists():
        raise FileNotFoundError(f"{instance_id}: no intent for arm {arm} at {path}")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("instance_id") != instance_id or record.get("anonymous_patch") != arm:
        raise ValueError(f"{path} is not arm {arm} of {instance_id}")
    if not isinstance(record.get("intent"), str) or not record["intent"].strip():
        raise ValueError(f"{path} has no intent text")
    return record["intent"]


def grade_path(outputs: Path, instance_id: str, arm: str, variant: str | None,
               invalid: bool = False) -> Path:
    stem = f"{'invalid_grade' if invalid else 'grade'}_{arm}"
    return outputs / "intent_scoring" / instance_id / f"{stem}{f'_{variant}' if variant else ''}.json"


def cmd_prompt_grade(args) -> int:
    spec = load_spec(args.outputs, args.instance_id, args.spec_variant)
    print(build_grade_prompt(_problem_statement(args, args.instance_id), spec["items"],
                             load_intent(args, args.instance_id, args.arm)))
    return 0


def cmd_grade(args) -> int:
    failed = False
    complete = make_complete(args)
    for instance_id in args.instance_id:
        try:
            spec = load_spec(args.outputs, instance_id, args.spec_variant)
            statement = _problem_statement(args, instance_id)
            intents = {arm: load_intent(args, instance_id, arm) for arm in args.arms}
        except (FileNotFoundError, ValueError, IssueNotFound) as exc:
            print(str(exc), file=sys.stderr)
            failed = True
            continue
        for arm in args.arms:
            try:
                record = build_grade(instance_id, arm, statement, spec, intents[arm],
                                     complete, variant=args.variant)
            except RuntimeError as exc:
                print(f"{instance_id} {arm}: {exc}", file=sys.stderr)
                failed = True
                continue
            record.update(model=args.model, reasoning_effort=args.reasoning,
                          intent_model=args.intent_model,
                          intent_reasoning=args.intent_reasoning,
                          spec_variant=args.spec_variant)
            ok_path = grade_path(args.outputs, instance_id, arm, args.variant)
            bad_path = grade_path(args.outputs, instance_id, arm, args.variant, invalid=True)
            _retire(ok_path)
            _retire(bad_path)
            path = bad_path if record["status"] == "invalid" else ok_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
            if record["status"] == "invalid":
                failed = True
                print(f"{instance_id} {arm}: INVALID {'; '.join(record['errors'][:3])} -> {path}",
                      file=sys.stderr)
                continue
            notes = [f"overall {record['overall']['score']:.2f}",
                     f"{record['counts']['flagged_items']} flagged"]
            if record["low_coverage"]:
                notes.append("LOW COVERAGE")
            if record["structural_repair"]["used"]:
                notes.append("repaired")
            if record["quote_repair"]["used"]:
                notes.append(f"{len(record['quote_repair']['changes'])} quote(s) repaired")
            first = record["responses"]["first"]
            took = "cached" if first["cached"] else f"{first['seconds']}s"
            print(f"{instance_id} {arm}: {', '.join(notes)} ({took}) -> {path}")
    return 1 if failed else 0


def cmd_show_grade(args) -> int:
    width = 96
    for instance_id in args.instance_id:
        for arm in args.arms:
            path = grade_path(args.outputs, instance_id, arm, args.variant)
            if not path.exists():
                print(f"{instance_id} {arm}: no grade at {path}", file=sys.stderr)
                continue
            g = json.loads(path.read_text(encoding="utf-8"))
            print(f"== {instance_id}  arm {arm}  ({g['prompt_version']})  overall "
                  f"{g['overall']['score']:.2f}{'  LOW COVERAGE' if g['low_coverage'] else ''}")
            for item in g["items"]:
                head = f"{item['id']:<8} {item['expects']:<6} {item['basis']:<13} {item['score']:.2f} "
                flags = f" [{', '.join(item['flags'])}]" if item["flags"] else ""
                print(textwrap.fill(item["reason"] + flags, width, initial_indent=head,
                                    subsequent_indent=" " * len(head)))
                if item["cases_not_satisfied"]:
                    print(textwrap.fill("missing: " + "; ".join(item["cases_not_satisfied"]), width,
                                        initial_indent=" " * len(head),
                                        subsequent_indent=" " * (len(head) + 2)))
                for problem in item["problems"]:
                    print(textwrap.fill(f"{problem['kind']}: {problem['text']}", width,
                                        initial_indent=" " * len(head),
                                        subsequent_indent=" " * (len(head) + 2)))
            for amb in g["ambiguities"]:
                flags = f" [{', '.join(amb['flags'])}]" if amb["flags"] else ""
                print(f"{amb['id']:<8} choice {amb['choice']}{flags}")
            print(textwrap.fill("overall: " + g["overall"]["reason"], width))
            print()
    return 0


# --- Step 5: unmask and score -----------------------------------------------

CSV_COLUMNS = [
    "instance_id", "drift", "drift_detectable", "dev_tests_fail", "status",
    "gold_intent_score", "cand_intent_score", "intent_gap", "signed_gap",
    "intent_disagreement", "disagreement_no_amb", "holistic_gap", "gold_overall",
    "cand_overall", "ordinal_baseline", "old_verdict", "old_verdict_flag",
    "items_scored", "amb_items", "items_not_mentioned_gold", "items_not_mentioned_cand",
    "items_untouched_gold", "items_untouched_cand", "flags", "low_coverage", "errors",
]


def scores_path(outputs: Path, instance_id: str, variant: str | None) -> Path:
    return outputs / "intent_scoring" / instance_id / f"intent_scores{f'_{variant}' if variant else ''}.json"


def find_alignment(comparisons: Path, instance_id: str, grades: dict) -> dict | None:
    """The old verdict that compared exactly the intents these grades used."""
    for path in sorted((comparisons / instance_id).glob("alignment_*_problem_only.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if all(record["inputs"][f"intent_{a.lower()}_sha256"] == grades[a]["inputs"]["intent_sha256"]
               for a in "AB"):
            return {**record, "_path": str(path)}
    return None


def cmd_score(args) -> int:
    failed = False
    for instance_id in args.instance_id:
        try:
            spec = load_spec(args.outputs, instance_id, args.spec_variant)
            grades = {}
            for arm in "AB":
                path = grade_path(args.outputs, instance_id, arm, args.variant)
                if not path.exists():
                    raise FileNotFoundError(f"{instance_id}: no grade for arm {arm} at {path}")
                grades[arm] = json.loads(path.read_text(encoding="utf-8"))
            alignment = find_alignment(args.comparisons, instance_id, grades)
            # Step 5 is the first step allowed to read the key.
            key = json.loads((args.packs / instance_id / "key.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            failed = True
            continue
        result = compute(spec, grades, key, alignment)
        record = {"instance_id": instance_id, "step": "intent_scores", "variant": args.variant,
                  "old_verdict_file": alignment.get("_path") if alignment else None, **result}
        if alignment is None and result["status"] == "ok":
            record["warnings"] = ["no old verdict used these exact intents; baselines empty"]
        path = scores_path(args.outputs, instance_id, args.variant)
        _retire(path)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        if result["status"] != "ok":
            failed = True
            print(f"{instance_id}: INVALID {'; '.join(result['errors'])} -> {path}", file=sys.stderr)
            continue
        print(f"{instance_id}: disagreement {result['intent_disagreement']:.3f} "
              f"(no AMB {result['disagreement_no_amb']:.3f}), gold {result['gold_intent_score']:.2f} "
              f"cand {result['cand_intent_score']:.2f}, old verdict {result['old_verdict']} -> {path}")
    return 1 if failed else 0


def cmd_table(args) -> int:
    labels = {}
    if args.labels and args.labels.exists():
        with args.labels.open(encoding="utf-8") as handle:
            labels = {row["instance_id"]: row for row in csv.DictReader(handle)}
    rows, missing = [], []
    for instance_id in args.instance_id:
        path = scores_path(args.outputs, instance_id, args.variant)
        if not path.exists():
            missing.append(instance_id)
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        label = labels.get(instance_id, {})
        row = {column: record.get(column) for column in CSV_COLUMNS}
        row.update(drift=label.get("drift"), drift_detectable=label.get("drift_detectable"),
                   dev_tests_fail=label.get("dev_tests_fail"),
                   flags=";".join(record.get("flags", [])),
                   errors=";".join(record.get("errors", [])))
        for column, value in row.items():
            if isinstance(value, float):
                row[column] = round(value, 4)
        rows.append(row)
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} row(s) -> {args.csv}")
    if missing:
        print("no scores for: " + ", ".join(missing), file=sys.stderr)
    return 1 if missing else 0


# --- Option B: pairwise graded judge -------------------------------------------

PAIR_COLUMNS = [
    "instance_id", "drift", "drift_detectable", "dev_tests_fail", "status",
    "pair_disagreement", "pair_max_diff", "pair_gold_score", "pair_cand_score",
    "pair_signed_gap", "pair_holistic_gap", "pair_gold_overall", "pair_cand_overall",
    "amb_differ", "amb_items", "new_behaviors", "new_dropped",
    "ordinal_baseline", "old_verdict", "old_verdict_flag", "flags", "errors",
]


def pair_path(outputs: Path, instance_id: str, variant: str | None, kind: str = "pair") -> Path:
    return outputs / "intent_scoring" / instance_id / f"{kind}{f'_{variant}' if variant else ''}.json"


def cmd_prompt_pair(args) -> int:
    spec = load_spec(args.outputs, args.instance_id, args.spec_variant)
    print(build_pair_prompt(_problem_statement(args, args.instance_id), spec["items"],
                            load_intent(args, args.instance_id, "A"),
                            load_intent(args, args.instance_id, "B")))
    return 0


def cmd_pair(args) -> int:
    failed = False
    complete = make_complete(args)
    for instance_id in args.instance_id:
        try:
            spec = load_spec(args.outputs, instance_id, args.spec_variant)
            statement = _problem_statement(args, instance_id)
            intents = {arm: load_intent(args, instance_id, arm) for arm in "AB"}
            record = build_pair(instance_id, statement, spec, intents, complete,
                                variant=args.variant)
        except (FileNotFoundError, ValueError, IssueNotFound, RuntimeError) as exc:
            print(f"{instance_id}: {exc}", file=sys.stderr)
            failed = True
            continue
        record.update(model=args.model, reasoning_effort=args.reasoning,
                      intent_model=args.intent_model, intent_reasoning=args.intent_reasoning,
                      spec_variant=args.spec_variant)
        ok_path = pair_path(args.outputs, instance_id, args.variant)
        bad_path = pair_path(args.outputs, instance_id, args.variant, "invalid_pair")
        _retire(ok_path)
        _retire(bad_path)
        path = bad_path if record["status"] == "invalid" else ok_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        if record["status"] == "invalid":
            failed = True
            print(f"{instance_id}: INVALID {'; '.join(record['errors'][:3])} -> {path}",
                  file=sys.stderr)
            continue
        notes = [f"{len(record['new_behaviors'])} new behavior(s)"]
        if record["dropped_new"]:
            notes.append(f"{len(record['dropped_new'])} dropped")
        flagged = sum(record["arms"][a]["counts"]["flagged_items"] for a in "AB")
        notes.append(f"{flagged} flagged")
        if record["structural_repair"]["used"]:
            notes.append("repaired")
        if record["quote_repair"]["used"]:
            notes.append(f"{len(record['quote_repair']['changes'])} quote(s) repaired")
        first = record["responses"]["first"]
        took = "cached" if first["cached"] else f"{first['seconds']}s"
        print(f"{instance_id}: {', '.join(notes)} ({took}) -> {path}")
    return 1 if failed else 0


def cmd_show_pair(args) -> int:
    width = 100
    for instance_id in args.instance_id:
        path = pair_path(args.outputs, instance_id, args.variant)
        if not path.exists():
            print(f"{instance_id}: no pairwise grade at {path}", file=sys.stderr)
            continue
        rec = json.loads(path.read_text(encoding="utf-8"))
        a = {i["id"]: i for i in rec["arms"]["A"]["items"]}
        b = {i["id"]: i for i in rec["arms"]["B"]["items"]}
        new = {n["id"]: n for n in rec["new_behaviors"]}
        print(f"== {instance_id}  ({rec['prompt_version']})  overall A "
              f"{rec['arms']['A']['overall']['score']:.2f}  B {rec['arms']['B']['overall']['score']:.2f}")
        for item_id in a:
            ia, ib = a[item_id], b[item_id]
            head = f"{item_id:<8} {ia['expects']:<6} A {ia['score']:.2f} B {ib['score']:.2f} "
            if item_id in new:
                print(textwrap.fill(f"[from {new[item_id]['source']}] {new[item_id]['statement']}",
                                    width, initial_indent=head, subsequent_indent=" " * len(head)))
                head = " " * len(head)
            for arm, it in (("A", ia), ("B", ib)):
                flags = f" [{', '.join(it['flags'])}]" if it["flags"] else ""
                print(textwrap.fill(f"{arm}: {it['reason']}{flags}", width, initial_indent=head,
                                    subsequent_indent=" " * (len(head) + 3)))
                head = " " * len(head)
                for problem in it["problems"]:
                    if problem["kind"] == "failure":
                        print(textwrap.fill(f"failure: {problem['text']}", width,
                                            initial_indent=" " * (len(head) + 3),
                                            subsequent_indent=" " * (len(head) + 5)))
        for drop in rec["dropped_new"]:
            print(f"DROPPED  {drop['id']}: {drop['statement']} ({drop['reason']})")
        ca = {x["id"]: x["choice"] for x in rec["arms"]["A"]["ambiguities"]}
        cb = {x["id"]: x["choice"] for x in rec["arms"]["B"]["ambiguities"]}
        for amb_id in ca:
            print(f"{amb_id:<8} choice A {ca[amb_id]}  B {cb[amb_id]}")
        print()
    return 0


def cmd_pair_score(args) -> int:
    failed = False
    for instance_id in args.instance_id:
        try:
            spec = load_spec(args.outputs, instance_id, args.spec_variant)
            path = pair_path(args.outputs, instance_id, args.variant)
            if not path.exists():
                raise FileNotFoundError(f"{instance_id}: no pairwise grade at {path}")
            pair = json.loads(path.read_text(encoding="utf-8"))
            grades = {a: {"inputs": {"intent_sha256": pair["inputs"][f"intent_{a.lower()}_sha256"]}}
                      for a in "AB"}
            alignment = find_alignment(args.comparisons, instance_id, grades)
            key = json.loads((args.packs / instance_id / "key.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            failed = True
            continue
        result = compute_pair(pair, spec, key, alignment)
        out = pair_path(args.outputs, instance_id, args.variant, "pair_scores")
        _retire(out)
        out.write_text(json.dumps({"instance_id": instance_id, "variant": args.variant,
                                   **result}, indent=2), encoding="utf-8")
        if result["status"] != "ok":
            failed = True
            print(f"{instance_id}: INVALID {'; '.join(result['errors'])}", file=sys.stderr)
            continue
        print(f"{instance_id}: disagreement {result['pair_disagreement']:.3f}, max diff "
              f"{result['pair_max_diff']:.2f}, gold {result['pair_gold_score']:.2f} cand "
              f"{result['pair_cand_score']:.2f}, NEW {result['new_behaviors']}, "
              f"AMB differ {result['amb_differ']}/{result['amb_items']}, old {result['old_verdict']}")
    return 1 if failed else 0


def cmd_pair_table(args) -> int:
    labels = {}
    if args.labels and args.labels.exists():
        with args.labels.open(encoding="utf-8") as handle:
            labels = {row["instance_id"]: row for row in csv.DictReader(handle)}
    rows, missing = [], []
    for instance_id in args.instance_id:
        path = pair_path(args.outputs, instance_id, args.variant, "pair_scores")
        if not path.exists():
            missing.append(instance_id)
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        label = labels.get(instance_id, {})
        row = {c: record.get(c) for c in PAIR_COLUMNS}
        row.update(instance_id=instance_id, drift=label.get("drift"),
                   drift_detectable=label.get("drift_detectable"),
                   dev_tests_fail=label.get("dev_tests_fail"),
                   flags=";".join(record.get("flags", [])), errors=";".join(record.get("errors", [])))
        rows.append({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PAIR_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} row(s) -> {args.csv}")
    if missing:
        print("no pairwise scores for: " + ", ".join(missing), file=sys.stderr)
    return 1 if missing else 0


def _shared(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--issues", type=Path, default=DEFAULT_ISSUES)
    parser.add_argument("--variant", help="cache variant for a repeat run, e.g. run2")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="intent-scoring", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    prompt = sub.add_parser("prompt-spec", help="print the Step 1 prompt (no model call)")
    prompt.add_argument("instance_id")
    _shared(prompt)
    prompt.set_defaults(func=cmd_prompt_spec)

    spec = sub.add_parser("spec", help="Step 1: build the issue-only checklist")
    spec.add_argument("instance_id", nargs="+")
    _shared(spec)
    spec.add_argument("--model", default=DEFAULT_MODEL)
    spec.add_argument("--reasoning", default="high")
    spec.add_argument("--max-tokens", type=int, default=65536,
                      help="completion budget including reasoning tokens")
    spec.add_argument("--force", action="store_true")
    spec.add_argument("--cache", type=Path, default=Path("cache/intent_scoring/llm"))
    spec.set_defaults(func=cmd_spec)

    show = sub.add_parser("show-spec", help="print saved checklists for review")
    show.add_argument("instance_id", nargs="+")
    _shared(show)
    show.set_defaults(func=cmd_show_spec)

    def _grading(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--packs", type=Path, default=Path("outputs/packs"),
                            help="where pack intents live (archive/old_outputs/packs for "
                                 "held-out instances)")
        parser.add_argument("--intent-model", default=DEFAULT_MODEL)
        parser.add_argument("--intent-reasoning", default="high")
        parser.add_argument("--spec-variant", help="use intent_spec_<variant>.json")

    pgrade = sub.add_parser("prompt-grade", help="print the Step 3 prompt (no model call)")
    pgrade.add_argument("instance_id")
    pgrade.add_argument("arm", choices=["A", "B"])
    _shared(pgrade)
    _grading(pgrade)
    pgrade.set_defaults(func=cmd_prompt_grade)

    grade = sub.add_parser("grade", help="Steps 3-4: grade each anonymous arm")
    grade.add_argument("instance_id", nargs="+")
    _shared(grade)
    _grading(grade)
    grade.add_argument("--arms", nargs="+", choices=["A", "B"], default=["A", "B"])
    grade.add_argument("--model", default=DEFAULT_MODEL)
    grade.add_argument("--reasoning", default="high")
    grade.add_argument("--max-tokens", type=int, default=65536)
    grade.add_argument("--force", action="store_true")
    grade.add_argument("--cache", type=Path, default=Path("cache/intent_scoring/llm"))
    grade.set_defaults(func=cmd_grade)

    sgrade = sub.add_parser("show-grade", help="print saved grades for review (still blind)")
    sgrade.add_argument("instance_id", nargs="+")
    _shared(sgrade)
    sgrade.add_argument("--arms", nargs="+", choices=["A", "B"], default=["A", "B"])
    sgrade.set_defaults(func=cmd_show_grade)

    score = sub.add_parser("score", help="Step 5: unmask and compute the drift signals")
    score.add_argument("instance_id", nargs="+")
    _shared(score)
    score.add_argument("--packs", type=Path, default=Path("outputs/packs"),
                       help="where key.json lives (archive/old_outputs/packs for held-out)")
    score.add_argument("--comparisons", type=Path, default=Path("outputs/intent_comparison"),
                       help="old verdicts, for the baselines")
    score.add_argument("--spec-variant")
    score.set_defaults(func=cmd_score)

    table = sub.add_parser("table", help="write the scores (plus hand labels) as a CSV")
    table.add_argument("instance_id", nargs="+")
    _shared(table)
    table.add_argument("--labels", type=Path,
                       default=Path("graphical_analysis/intent_alignment_batches_00-08_clean.csv"))
    table.add_argument("--csv", type=Path, default=Path("outputs/intent_scoring/intent_scores.csv"))
    table.set_defaults(func=cmd_table)

    pprompt = sub.add_parser("prompt-pair", help="print the option B prompt (no model call)")
    pprompt.add_argument("instance_id")
    _shared(pprompt)
    _grading(pprompt)
    pprompt.set_defaults(func=cmd_prompt_pair)

    pair = sub.add_parser("pair", help="option B: grade both arms side by side")
    pair.add_argument("instance_id", nargs="+")
    _shared(pair)
    _grading(pair)
    pair.add_argument("--model", default=DEFAULT_MODEL)
    pair.add_argument("--reasoning", default="high")
    pair.add_argument("--max-tokens", type=int, default=65536)
    pair.add_argument("--force", action="store_true")
    pair.add_argument("--cache", type=Path, default=Path("cache/intent_scoring/llm"))
    pair.set_defaults(func=cmd_pair)

    spair = sub.add_parser("show-pair", help="print pairwise grades for review (still blind)")
    spair.add_argument("instance_id", nargs="+")
    _shared(spair)
    spair.set_defaults(func=cmd_show_pair)

    pscore = sub.add_parser("pair-score", help="option B: unmask and compute signals")
    pscore.add_argument("instance_id", nargs="+")
    _shared(pscore)
    pscore.add_argument("--packs", type=Path, default=Path("outputs/packs"))
    pscore.add_argument("--comparisons", type=Path, default=Path("outputs/intent_comparison"))
    pscore.add_argument("--spec-variant")
    pscore.set_defaults(func=cmd_pair_score)

    ptable = sub.add_parser("pair-table", help="write option B scores (plus labels) as a CSV")
    ptable.add_argument("instance_id", nargs="+")
    _shared(ptable)
    ptable.add_argument("--labels", type=Path,
                        default=Path("graphical_analysis/intent_alignment_batches_00-08_clean.csv"))
    ptable.add_argument("--csv", type=Path, default=Path("outputs/intent_scoring/pair_scores.csv"))
    ptable.set_defaults(func=cmd_pair_table)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, IssueNotFound, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
