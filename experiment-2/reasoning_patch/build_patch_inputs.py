"""Build experiment C's input records: experiment A's record + candidate patch + base code.

For each instance in experiment-2/exp_population/batches/batch_*.txt:
    outputs/reasoning_inputs/<id>.json                 experiment A's record (problem
                                                        statement, specs, R001..., FINAL)
  + candidate_diff, dropped_scratch_files, base_context
                                                        from ground_truth_labelling/build_inputs.py
                                                        (experiment 1's rule, unchanged: new files at
                                                        the repository root are scratch and removed;
                                                        base context = innermost enclosing base-commit
                                                        function/method of every edited line)
  -> outputs/reasoning_patch_inputs/<id>.json

Checks: the problem statement matches experiment A's record exactly, and the cleaned
patch is not empty. If any instance fails, nothing is written.

Usage (from the SDSL root):
    python experiment-2/reasoning_patch/build_patch_inputs.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]           # experiment-2/
sys.path.insert(0, str(EXP / "ground_truth_labelling"))
import build_inputs  # noqa: E402  (experiment 1's builder, copied unchanged into experiment 2)

BATCHES = EXP / "exp_population" / "batches"
A_INPUTS = EXP / "outputs" / "reasoning_inputs"
OUT = EXP / "outputs" / "reasoning_patch_inputs"


def main() -> int:
    meta = {}
    with build_inputs.DATASET.open(encoding="utf-8") as handle:
        for line in handle:
            rec = json.loads(line)
            meta[rec["instance_id"]] = rec

    ids = []
    for path in sorted(BATCHES.glob("batch_*.txt")):
        ids += [line.strip() for line in path.open() if line.strip()]

    records, failed = {}, {}
    for iid in ids:
        record = json.loads((A_INPUTS / f"{iid}.json").read_text(encoding="utf-8"))
        bundle = build_inputs.build(iid, meta)
        errors = []
        if bundle["problem_statement"] != record["problem_statement"]:
            errors.append("problem statement differs from experiment A's record")
        if not bundle["candidate_diff"].strip():
            errors.append("candidate patch is empty after removing scratch files")
        if errors:
            failed[iid] = errors
            continue
        record.update(candidate_diff=bundle["candidate_diff"],
                      dropped_scratch_files=bundle["dropped_scratch_files"],
                      base_context=bundle["base_context"],
                      context_rule=bundle["context_rule"])
        records[iid] = record
        print(f"{iid:28} patch {len(bundle['candidate_diff'].splitlines()):4} lines  "
              f"base blocks {len(bundle['base_context'])}  "
              f"scratch removed {bundle['dropped_scratch_files'] or '-'}")

    if failed:
        for iid, errors in failed.items():
            print(f"{iid:28} FAILED: {'; '.join(errors)}", file=sys.stderr)
        print("nothing written", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for iid, record in records.items():
        (OUT / f"{iid}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    print(f"wrote {len(records)} file(s) -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
