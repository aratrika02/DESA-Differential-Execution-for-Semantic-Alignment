"""Build the judge's input records (Experiment 2, Step 3).

Packaging only: no analysis, no new or reworded specifications.

For each instance in experiment-2/exp_population/batches/batch_*.txt it combines
    problem_statement  cache/dataset/swe_bench_verified.jsonl, copied exactly
    specifications     experiment-2/intent_spec/<batch>/<id>_spec.json "items", selected fields
                       copied unchanged: id, type, state_kind (STATE only), statement,
                       issue_quote, options (AMB only)
    reasoning_steps    experiment-2/outputs/reasoning_blocks/<id>.json (Step 2), as
                       {"id": "R001", "step": <assistant turn>, "text": ...}
    closing_summary    same file, as {"id": "FINAL", "step": <assistant turn>, "text": ...}
and writes
    experiment-2/outputs/reasoning_inputs.jsonl   one record per line (no labels)
    experiment-2/outputs/reasoning_inputs/<id>.json  the same record, one file per instance
    experiment-2/outputs/eval_labels.json         {instance_id: "aligned" | "misaligned"}
                                                  from ground_truth_labelling/llm_labels.csv
                                                  (llm_label 0 -> aligned, 1 -> misaligned)

Every record is validated first; if any record fails, nothing is written.

Usage (from the SDSL root):
    python experiment-2/reasoning_drift/build_inputs.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]           # experiment-2/
ROOT = EXP.parent                                   # SDSL/
DATASET = ROOT / "cache" / "dataset" / "swe_bench_verified.jsonl"
BATCHES = EXP / "exp_population" / "batches"
SPECS = EXP / "intent_spec"
REASONING = EXP / "outputs" / "reasoning_blocks"
ARTIFACTS = EXP / "candidate_artifacts"
LABELS_CSV = EXP / "ground_truth_labelling" / "llm_labels.csv"
OUT_INPUTS = EXP / "outputs" / "reasoning_inputs.jsonl"
OUT_LABELS = EXP / "outputs" / "eval_labels.json"
OUT_DIR = EXP / "outputs" / "reasoning_inputs"

SPEC_FIELDS = ["id", "type", "state_kind", "statement", "issue_quote", "options"]
LABEL_NAMES = {"0": "aligned", "1": "misaligned"}


def instances() -> list[tuple[str, str]]:
    """(batch, instance_id) in batch-file order."""
    out = []
    for path in sorted(BATCHES.glob("batch_*.txt")):
        out += [(path.stem, line.strip()) for line in path.open() if line.strip()]
    return out


def select_fields(item: dict) -> dict:
    kept = {}
    for field in SPEC_FIELDS:
        if field == "state_kind" and item.get("type") != "STATE":
            continue
        if field == "options" and item.get("type") != "AMB":
            continue
        if field in item:
            kept[field] = item[field]
    return kept


def build_record(iid: str, problem_statement: str, spec: dict, reasoning: dict) -> dict:
    return {
        "instance_id": iid,
        "problem_statement": problem_statement,
        "specifications": [select_fields(item) for item in spec["items"]],
        "reasoning_steps": [{"id": b["id"], "step": b["assistant_turn"], "text": b["text"]}
                            for b in reasoning["reasoning_blocks"]],
        "closing_summary": {"id": "FINAL", "step": reasoning["closing_summary"]["assistant_turn"],
                            "text": reasoning["closing_summary"]["text"]},
    }


def validate(record: dict, spec: dict, reasoning: dict) -> list[str]:
    errors = []
    iid = record["instance_id"]

    # problem statement
    if not record["problem_statement"].strip():
        errors.append("problem statement is empty")
    expected_sha = spec.get("inputs", {}).get("problem_statement_sha256")
    actual_sha = hashlib.sha256(record["problem_statement"].encode("utf-8")).hexdigest()
    if expected_sha and expected_sha != actual_sha:
        errors.append("problem statement differs from the one the spec was built from")

    # specifications
    specs = record["specifications"]
    if not specs:
        errors.append("no specifications")
    ids = [s.get("id") for s in specs]
    if len(ids) != len(set(ids)):
        errors.append("specification IDs are not unique")
    for s, original in zip(specs, spec["items"]):
        if s.get("type") == "STATE" and not s.get("state_kind"):
            errors.append(f"{s.get('id')}: STATE without state_kind")
        if any(s[k] != original[k] for k in s):
            errors.append(f"{s.get('id')}: content differs from the stored spec")

    # reasoning
    if not reasoning.get("complete") or not reasoning["metadata"].get("closing_summary_found"):
        errors.append("reasoning file is not a complete trajectory")
    if not record["reasoning_steps"]:
        errors.append("no reasoning steps")
    if not record["closing_summary"]["text"].strip():
        errors.append("closing summary is empty")

    # no action, patch, tool or test output: every block must be the exact text of an
    # assistant message in the trajectory
    messages = json.loads((ARTIFACTS / iid / "trajectory.json").read_text(encoding="utf-8"))
    blocks = reasoning["reasoning_blocks"] + [reasoning["closing_summary"]]
    for b in blocks:
        m = messages[b["message_index"]]
        text = "\n".join(p.get("text", "") for p in m.get("content") or []
                         if isinstance(p, dict) and p.get("type") == "text")
        if m.get("role") != "assistant" or text != b["text"]:
            errors.append(f"{b['id']}: not the exact text of an assistant message")
    return errors


def main() -> int:
    statements = {}
    with DATASET.open(encoding="utf-8") as handle:
        for line in handle:
            rec = json.loads(line)
            statements[rec["instance_id"]] = rec["problem_statement"]
    with LABELS_CSV.open(encoding="utf-8") as handle:
        labels = {r["instance_id"]: r["llm_label"] for r in csv.DictReader(handle)}

    records, eval_labels, failed = [], {}, {}
    for batch, iid in instances():
        spec = json.loads((SPECS / batch / f"{iid}_spec.json").read_text(encoding="utf-8"))
        reasoning = json.loads((REASONING / f"{iid}.json").read_text(encoding="utf-8"))
        record = build_record(iid, statements[iid], spec, reasoning)
        errors = validate(record, spec, reasoning)
        if labels.get(iid) not in LABEL_NAMES:
            errors.append(f"no 0/1 label in llm_labels.csv (found {labels.get(iid)!r})")
        if errors:
            failed[iid] = errors
            continue
        records.append(record)
        eval_labels[iid] = LABEL_NAMES[labels[iid]]
        print(f"{iid:28} {batch}  {len(record['specifications'])} specs  "
              f"{len(record['reasoning_steps'])} steps + FINAL  ok")

    if failed:
        for iid, errors in failed.items():
            print(f"{iid:28} FAILED: {'; '.join(errors)}", file=sys.stderr)
        print("nothing written", file=sys.stderr)
        return 1

    with OUT_INPUTS.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for record in records:
        (OUT_DIR / f"{record['instance_id']}.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    OUT_LABELS.write_text(json.dumps(eval_labels, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} records -> {OUT_INPUTS}")
    print(f"wrote {len(records)} files   -> {OUT_DIR}/")
    print(f"wrote {len(eval_labels)} labels  -> {OUT_LABELS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
