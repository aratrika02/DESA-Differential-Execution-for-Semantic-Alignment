"""Run the LLM annotator and collect ground-truth labels (y).

For each instance: build the input bundle and prompt (build_inputs.py,
build_prompt.py), call the model through OpenRouter, validate the JSON answer,
check that every quoted line really appears in the inputs, and save the result.

    python experiment-1/ground_truth_labelling/annotate.py --model <openrouter-id> --batch 01
    python experiment-1/ground_truth_labelling/annotate.py --model <id> ID [ID ...]
    python experiment-1/ground_truth_labelling/annotate.py --model <id> --batch 01 --dry-run
    python experiment-1/ground_truth_labelling/annotate.py --model <id> --pilot

Pilot (--pilot): leave-one-out on the 4 reference examples. For each example the
prompt shows only the other three, the model labels the held-out one, and the
result is compared with the expert label. Written to pilot/, never to llm_labels.csv.

Options:
  --model       OpenRouter model id (required), e.g. vendor/model-name
  --reasoning   reasoning effort passed to OpenRouter (default: none sent)
  --max-tokens  completion budget, including reasoning (default 32000)
  --runs        independent runs per instance (default 2); disagreements are flagged.
                To break a tie, rerun that instance with --runs 3: runs 1-2 come from the
                cache and the majority of the three labels is used (decision "majority 2/3").
  --force       ignore cached responses
  --dry-run     build inputs and prompts only; no model call

Writes:
  llm_runs/<id>/run<k>.json   full answer, validation, model and prompt hash
  llm_labels.csv              one row per instance (merged across invocations)
  run_manifest.json           model, settings, prompt version, definitions hash

Caching: responses are cached in cache/ground_truth/llm/ by prompt + model +
settings + run number, so rerunning a finished instance makes no call.
Structural problems (bad JSON, missing keys, bad label) get ONE repair call.
Quote mismatches are flagged, not repaired.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import build_inputs  # noqa: E402
import build_prompt  # noqa: E402
from intent_comparison.transport import call_openrouter, extract_json  # noqa: E402

CACHE = ROOT / "cache" / "ground_truth" / "llm"
RUNS = HERE / "llm_runs"
PILOT = HERE / "pilot"
LABELS_CSV = HERE / "llm_labels.csv"
MANIFEST = HERE / "run_manifest.json"
CATEGORIES = HERE.parent / "exp_population" / "batches" / "batch_categories.csv"

LABELS = {"0", "1", "undetermined"}
CONFIDENCE = {"high", "medium", "low"}
KEYS = ["required_change", "preservation_contracts", "candidate_behavioral_rule",
        "conflicting_rule", "violated_requirement", "consequence", "patch_evidence",
        "problem_statement_evidence", "missing_information", "reason", "label", "confidence"]


# --------------------------------------------------------------------------- inputs

def ensure_inputs(ids: list[str]) -> None:
    need = [i for i in build_prompt.EXAMPLES + ids
            if not (build_inputs.OUT / f"{i}.json").exists()]
    if not need:
        return
    meta = {}
    for line in build_inputs.DATASET.open(encoding="utf-8"):
        rec = json.loads(line)
        meta[rec["instance_id"]] = rec
    build_inputs.OUT.mkdir(exist_ok=True)
    for iid in need:
        bundle = build_inputs.build(iid, meta)
        (build_inputs.OUT / f"{iid}.json").write_text(json.dumps(bundle, indent=2) + "\n",
                                                      encoding="utf-8")
        print(f"   built inputs/{iid}.json")


# --------------------------------------------------------------------------- checks

def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_diff_markers(text: str) -> str:
    out = []
    for line in text.splitlines():
        out.append(line[1:] if line[:1] in "+- " else line)
    return "\n".join(out)


def quote_found(quote: str, *haystacks: str) -> bool:
    q = _norm(_strip_diff_markers(quote))
    if not q:
        return False
    return any(q in _norm(_strip_diff_markers(h)) for h in haystacks)


def normalise_label(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip().strip('"').lower()
    return text if text in LABELS else None


def structural_errors(answer: dict | None) -> list[str]:
    if answer is None:
        return ["the answer is not a JSON object"]
    errors = [f"missing key {k!r}" for k in KEYS if k not in answer]
    label = normalise_label(answer.get("label"))
    if label is None:
        errors.append(f"label must be \"0\", \"1\" or \"undetermined\", got {answer.get('label')!r}")
    if answer.get("confidence") not in CONFIDENCE:
        errors.append(f"confidence must be high/medium/low, got {answer.get('confidence')!r}")
    for key in ("patch_evidence", "problem_statement_evidence"):
        if key in answer and not isinstance(answer[key], list):
            errors.append(f"{key} must be a list of strings")
    if label == "1":
        for key in ("conflicting_rule", "violated_requirement", "consequence"):
            if not answer.get(key):
                errors.append(f"label \"1\" requires a non-null {key}")
    if label == "undetermined" and not answer.get("missing_information"):
        errors.append("label \"undetermined\" requires missing_information")
    if not answer.get("reason"):
        errors.append("reason is empty")
    return errors


def quote_flags(answer: dict, bundle: dict) -> list[str]:
    diff, ps = bundle["candidate_diff"], bundle["problem_statement"]
    base = "\n".join(b["code"] for b in bundle["base_context"])
    flags = []
    for q in answer.get("patch_evidence") or []:
        if not quote_found(str(q), diff, base):
            flags.append(f"patch quote not found: {str(q)[:80]!r}")
    for q in answer.get("problem_statement_evidence") or []:
        if not quote_found(str(q), ps):
            flags.append(f"problem-statement quote not found: {str(q)[:80]!r}")
    if not answer.get("patch_evidence"):
        flags.append("no patch evidence given")
    if not answer.get("problem_statement_evidence"):
        flags.append("no problem-statement evidence given")
    return flags


# --------------------------------------------------------------------------- model

def annotate_one(iid: str, run: int, args, examples_used=None, out_root=None) -> dict:
    messages = build_prompt.build_messages(iid, examples_used)
    system, user = messages[0]["content"], messages[1]["content"]
    phash = build_prompt.prompt_hash(messages)
    common = dict(system=system, model=args.model, reasoning_effort=args.reasoning,
                  prompt_version=build_prompt.PROMPT_VERSION, cache_dir=CACHE,
                  max_tokens=args.max_tokens, force=args.force)

    response = call_openrouter(user, variant=f"run{run}", **common)
    answer = extract_json(response.text)
    errors = structural_errors(answer)
    repaired = False
    if errors:
        repair_prompt = (user + "\n\n# Your previous answer\n\n" + response.text
                         + "\n\n# Problems with it\n\n" + "\n".join(f"- {e}" for e in errors)
                         + "\n\nReturn the corrected JSON object only. Keep your judgement "
                           "unless a problem above requires changing it.")
        response = call_openrouter(repair_prompt, variant=f"run{run}-repair", **common)
        answer = extract_json(response.text)
        errors = structural_errors(answer)
        repaired = True

    bundle = build_prompt.load_bundle(iid)
    flags = quote_flags(answer, bundle) if answer else []
    record = {
        "instance_id": iid, "run": run, "model": args.model, "reasoning": args.reasoning,
        "max_tokens": args.max_tokens, "prompt_version": build_prompt.PROMPT_VERSION,
        "prompt_hash": phash, "cached": response.cached, "seconds": round(response.seconds, 1),
        "repaired": repaired, "valid": not errors, "errors": errors, "quote_flags": flags,
        "label": normalise_label(answer.get("label")) if answer else None,
        "answer": answer, "raw_text": response.text if not answer else None,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
    }
    record["examples_used"] = list(examples_used or build_prompt.EXAMPLES)
    out = (out_root or RUNS) / iid / f"run{run}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


# --------------------------------------------------------------------------- outputs

def load_categories() -> dict[str, tuple[str, str]]:
    if not CATEGORIES.exists():
        return {}
    with CATEGORIES.open(encoding="utf-8") as handle:
        return {r["instance_id"]: (r["batch"], r["category"]) for r in csv.DictReader(handle)}


def summarise(iid: str, records: list[dict], categories: dict) -> dict:
    labels = [r["label"] for r in records]
    valid = all(r["valid"] for r in records)
    agree = valid and len(set(labels)) == 1
    top, top_n = Counter(labels).most_common(1)[0] if labels else (None, 0)
    if not valid:
        final, decision = "invalid", "invalid"
    elif agree:
        final, decision = labels[0], "unanimous"
    elif len(records) >= 3 and top_n > len(records) / 2:
        final, decision = top, f"majority {top_n}/{len(records)}"
    else:
        final, decision = "disagree", "disagree"
    batch, category = categories.get(iid, ("", ""))
    first = records[0].get("answer") or {}
    row = {"instance_id": iid, "batch": batch, "category": category, "llm_label": final,
           "decision": decision, "agree": agree, "runs": len(records),
           "labels": ";".join(str(l) for l in labels),
           "confidence": ";".join(str((r.get("answer") or {}).get("confidence")) for r in records),
           "quote_flags": sum(len(r["quote_flags"]) for r in records),
           "repaired": any(r["repaired"] for r in records),
           "errors": "; ".join(e for r in records for e in r["errors"]),
           "reason_run1": first.get("reason", ""),
           "conflicting_rule_run1": first.get("conflicting_rule") or "",
           "missing_information_run1": first.get("missing_information") or ""}
    return row


COLUMNS = ["instance_id", "batch", "category", "llm_label", "decision", "agree", "runs", "labels",
           "confidence", "quote_flags", "repaired", "errors", "reason_run1",
           "conflicting_rule_run1", "missing_information_run1"]


def write_csv(rows: dict[str, dict]) -> None:
    existing = {}
    if LABELS_CSV.exists():
        with LABELS_CSV.open(encoding="utf-8") as handle:
            existing = {r["instance_id"]: r for r in csv.DictReader(handle)}
    for row in existing.values():  # rows written before the "decision" column existed
        if not row.get("decision"):
            row["decision"] = "unanimous" if row.get("agree") == "True" else row.get("llm_label", "")
    existing.update(rows)
    with LABELS_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for iid in sorted(existing, key=lambda i: (existing[i].get("batch", ""), i)):
            writer.writerow({c: existing[iid].get(c, "") for c in COLUMNS})


def run_pilot(args) -> int:
    _, expert, _ = build_prompt.load_definitions()
    rows, failed = [], []
    for iid in build_prompt.EXAMPLES:
        others = [e for e in build_prompt.EXAMPLES if e != iid]
        labels = []
        for run in range(1, args.runs + 1):
            try:
                rec = annotate_one(iid, run, args, examples_used=others, out_root=PILOT)
            except RuntimeError as exc:
                print(f"{iid} run{run}: FAILED {exc}", file=sys.stderr)
                failed.append(f"{iid} run{run}")
                break
            labels.append(rec["label"])
            conf = (rec.get("answer") or {}).get("confidence")
            status = "ok" if rec["valid"] else "INVALID " + "; ".join(rec["errors"])
            print(f"{iid:28} run{run}  expert {expert[iid][0]}  llm {str(rec['label']):12} "
                  f"conf {str(conf):6} quotes-flagged {len(rec['quote_flags'])}  {status}",
                  flush=True)
            rows.append({"instance_id": iid, "run": run, "expert_label": expert[iid][0],
                         "llm_label": rec["label"], "match": rec["label"] == expert[iid][0],
                         "confidence": conf, "valid": rec["valid"],
                         "quote_flags": len(rec["quote_flags"]),
                         "reason": (rec.get("answer") or {}).get("reason", "")})
    if rows:
        PILOT.mkdir(exist_ok=True)
        path = PILOT / "pilot_results.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        hits = sum(r["match"] for r in rows)
        print(f"\npilot: {hits}/{len(rows)} runs match the expert label -> {path}")
        write_manifest(args, build_prompt.EXAMPLES, mode="pilot")
    if failed:
        print(f"!! failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def write_manifest(args, ids: list[str], mode: str = "annotate") -> None:
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {"invocations": []}
    defs = (HERE / "definitions.md").read_bytes()
    manifest["invocations"].append({
        "date": dt.datetime.now().isoformat(timespec="seconds"), "mode": mode,
        "model": args.model, "reasoning": args.reasoning, "max_tokens": args.max_tokens,
        "runs": args.runs, "temperature": 0, "force": args.force,
        "prompt_version": build_prompt.PROMPT_VERSION,
        "definitions_sha256": hashlib.sha256(defs).hexdigest()[:16],
        "context_rule": build_inputs.CONTEXT_RULE, "instances": ids,
    })
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("instance_id", nargs="*")
    parser.add_argument("--batch", help="e.g. 01")
    parser.add_argument("--model", required=True)
    parser.add_argument("--reasoning", default=None,
                        choices=["none", "minimal", "low", "medium", "high"])
    parser.add_argument("--max-tokens", type=int, default=32000)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--pilot", action="store_true",
                        help="leave-one-out on the 4 reference examples")
    args = parser.parse_args()

    if args.pilot:
        ensure_inputs([])
        if args.dry_run:
            for iid in build_prompt.EXAMPLES:
                others = [e for e in build_prompt.EXAMPLES if e != iid]
                messages = build_prompt.build_messages(iid, others)
                chars = sum(len(m["content"]) for m in messages)
                print(f"pilot {iid:28} ~{chars // 4} tokens  examples {len(others)}")
            print("dry run: no model calls")
            return 0
        return run_pilot(args)

    ids = list(args.instance_id)
    if args.batch:
        ids += [l.strip() for l in (build_inputs.BATCHES / f"batch_{args.batch}.txt").open()
                if l.strip()]
    if not ids:
        parser.error("give instance IDs or --batch")
    bad = [i for i in ids if i in build_prompt.EXAMPLES]
    if bad:
        parser.error(f"reference examples cannot be annotated: {bad}")

    ensure_inputs(ids)
    if args.dry_run:
        build_prompt.PROMPTS.mkdir(exist_ok=True)
        for iid in ids:
            messages = build_prompt.build_messages(iid)
            chars = sum(len(m["content"]) for m in messages)
            print(f"{iid:32} ~{chars // 4} tokens  hash {build_prompt.prompt_hash(messages)}")
        print("dry run: no model calls")
        return 0

    categories = load_categories()
    rows, failed = {}, []
    for iid in ids:
        records = []
        for run in range(1, args.runs + 1):
            try:
                rec = annotate_one(iid, run, args)
            except RuntimeError as exc:
                print(f"{iid} run{run}: FAILED {exc}", file=sys.stderr)
                failed.append(f"{iid} run{run}")
                break
            records.append(rec)
            status = "ok" if rec["valid"] else "INVALID " + "; ".join(rec["errors"])
            conf = (rec.get("answer") or {}).get("confidence")
            print(f"{iid:32} run{run}  label {str(rec['label']):12} conf {str(conf):6} "
                  f"quotes-flagged {len(rec['quote_flags'])}  "
                  f"{'cached' if rec['cached'] else str(rec['seconds']) + 's'}  {status}",
                  flush=True)
        if len(records) == args.runs:
            rows[iid] = summarise(iid, records, categories)
    if rows:
        write_csv(rows)
        write_manifest(args, list(rows))
        print(f"wrote {len(rows)} row(s) -> {LABELS_CSV}")
    if failed:
        print(f"!! failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
