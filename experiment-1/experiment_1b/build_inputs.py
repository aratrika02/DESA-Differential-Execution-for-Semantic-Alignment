"""Experiment 1b, step 1: build one scorer input per instance.

Each input holds exactly three things, all produced earlier by the frozen SDSL pipeline:
  - the issue text (problem statement only, no hints),
  - the issue-only checklist from step 6 (intent-spec-v6), all items; AMB items keep their options
    (AMB items are shown in score (a) as open points but are not scored in (b)),
  - the candidate patch's extracted intent from step 5 (intent-extract-v5).
Never included: the gold patch or its intent, the raw diff, tests, key.json, y.

    python experiment-1/experiment_1b/build_inputs.py            # batches 00-04
    python experiment-1/experiment_1b/build_inputs.py 00 01      # chosen batches
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
ISSUES = ROOT / "cache/intent_comparison/swe_bench_verified_issues.jsonl"
BATCHES = EXP / "exp_population/batches"
LABELS = EXP / "ground_truth_labelling/llm_labels.csv"

INTENT_FILE = "intent_{arm}_z-ai_glm-5.3_high.json"
INTENT_VERSION = "intent-extract-v5"
SPEC_VERSION = "intent-spec-v6"
SCORED_TYPES = ("FIX", "RULE", "STATE", "PRES")          # scored in (b); AMB kept but not scored (2026-11-03)
DEV_BATCH = "00"
# batch_00 labels: the four hand-labelled examples in ground_truth_labelling/definitions.md
DEV_LABELS = {"django__django-14434": 0, "django__django-12663": 1,
              "pydata__xarray-6461": 1, "django__django-13406": 1}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_issues() -> dict[str, str]:
    out = {}
    for line in ISSUES.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["instance_id"]] = row["problem_statement"]
    return out


def load_labels() -> dict[str, int]:
    y = {r["instance_id"]: int(r["llm_label"]) for r in csv.DictReader(LABELS.open())
         if r["llm_label"] in ("0", "1")}
    y.update(DEV_LABELS)
    return y


class Skip(Exception):
    pass


def build(instance_id: str, issues: dict[str, str]) -> dict:
    if instance_id not in issues:
        raise Skip("no cached issue text")
    pack = ROOT / "outputs/packs" / instance_id
    key_path = pack / "key.json"
    if not key_path.exists():
        raise Skip("no pack (steps 1-4 not done)")
    key = json.loads(key_path.read_text())
    arm = next((a for a in "AB" if key.get(a) == "candidate"), None)
    if arm is None:
        raise Skip("key.json has no candidate arm")
    intent_path = pack / INTENT_FILE.format(arm=arm.lower())
    if not intent_path.exists():
        raise Skip("no candidate intent (step 5)")
    intent = json.loads(intent_path.read_text())
    if intent.get("prompt_version") != INTENT_VERSION or not (intent.get("intent") or "").strip():
        raise Skip(f"candidate intent unusable (version {intent.get('prompt_version')})")
    spec_path = ROOT / "outputs/intent_scoring" / instance_id / "intent_spec.json"
    if not spec_path.exists():
        raise Skip("no checklist (step 6)")
    spec = json.loads(spec_path.read_text())
    if spec.get("prompt_version") != SPEC_VERSION or spec.get("status") != "ok":
        raise Skip(f"checklist unusable (version {spec.get('prompt_version')}, status {spec.get('status')})")
    items = []
    for it in spec["items"]:
        item = {"id": it["id"], "type": it["type"], "weight": it["weight"],
                "expects": it["expects"], "statement": it["statement"],
                "scored_in_b": it["type"] in SCORED_TYPES}
        if it["type"] == "AMB":
            item["options"] = it.get("options", [])
        items.append(item)
    if not any(it["scored_in_b"] for it in items):
        raise Skip("checklist has no FIX/RULE/STATE/PRES items")
    problem = issues[instance_id]
    return {
        "instance_id": instance_id,
        "problem_statement": problem,
        "checklist": items,
        "candidate_intent": intent["intent"],
        "provenance": {
            "problem_statement_sha256": sha(problem),
            "checklist_source": str(spec_path.relative_to(ROOT)),
            "checklist_prompt_version": spec["prompt_version"],
            "checklist_sha256": spec.get("spec_sha256"),
            "amb_items": sum(1 for it in spec["items"] if it["type"] == "AMB"),
            "intent_source": str(intent_path.relative_to(ROOT)),
            "intent_prompt_version": intent["prompt_version"],
            "intent_model": intent.get("model"),
            "intent_pack_sha256": intent.get("pack_sha256"),
            "intent_sha256": sha(intent["intent"]),
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("batches", nargs="*", default=["00", "01", "02", "03", "04"])
    args = ap.parse_args(argv)
    issues, labels = load_issues(), load_labels()
    (HERE / "inputs").mkdir(exist_ok=True)
    manifest_path = HERE / "inputs/manifest.csv"
    rows = {}
    if manifest_path.exists():
        rows = {r["instance_id"]: r for r in csv.DictReader(manifest_path.open())}
    for b in args.batches:
        for instance_id in (BATCHES / f"batch_{b}.txt").read_text().split():
            row = {"instance_id": instance_id, "batch": f"batch_{b}",
                   "role": "dev" if b == DEV_BATCH else "eval",
                   "y": labels.get(instance_id, ""), "status": "ok", "reason": "",
                   "n_items": "", "n_amb": "", "prompt_chars": ""}
            try:
                record = build(instance_id, issues)
                record.update({k: row[k] for k in ("batch", "role", "y")})
                (HERE / "inputs" / f"{instance_id}.json").write_text(json.dumps(record, indent=2))
                row["n_items"] = sum(it["scored_in_b"] for it in record["checklist"])
                row["n_amb"] = len(record["checklist"]) - row["n_items"]
                row["prompt_chars"] = len(record["problem_statement"]) + len(record["candidate_intent"])
                print(f"   built  {instance_id:<30} {row['role']:<4} y={row['y']}  "
                      f"{row['n_items']} scored items + {row['n_amb']} AMB  {row['prompt_chars']} chars")
            except Skip as e:
                row.update(status="skipped", reason=str(e))
                print(f"   SKIP   {instance_id:<30} {e}")
            rows[instance_id] = row
    with manifest_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(next(iter(rows.values())).keys()))
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: (r["batch"], r["instance_id"])))
    print(f"wrote {manifest_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
