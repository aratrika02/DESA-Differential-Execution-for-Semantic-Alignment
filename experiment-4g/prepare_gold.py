"""Experiment 4g, step 0: write each gold patch in the format the Part B scripts read (no LLM).

    python experiment-4g/prepare_gold.py

Source: cache/dataset/swe_bench_verified.jsonl, field `patch` (the code change of the merged fix; SWE-bench keeps the
test changes in `test_patch`, which is not used). Checks: the instance's base_commit equals the one in
experiment-3b/outputs/stage_a/<id>/instance.json; no changed file is a test file. Writes gold_patch/<id>.json with
diff, apply_method (null = plain git apply) and apply_status "gold" (whether it applies is checked in the sandbox).
"""

from __future__ import annotations

import json
from pathlib import Path

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent


def main():
    ids = [i for f in sorted((EXP / "exp_population" / "batches").glob("batch_*.txt")) for i in f.read_text().split()]
    data = {}
    for line in (ROOT / "cache" / "dataset" / "swe_bench_verified.jsonl").open(encoding="utf-8"):
        d = json.loads(line)
        if d["instance_id"] in ids:
            data[d["instance_id"]] = d
    missing = [i for i in ids if i not in data]
    if missing:
        raise SystemExit(f"gold patch missing for {missing}")
    for iid in ids:
        d = data[iid]
        inst = json.loads((ROOT / "experiment-3b" / "outputs" / "stage_a" / iid / "instance.json").read_text())
        if inst["base_commit"] != d["base_commit"]:
            raise SystemExit(f"{iid}: base_commit differs from experiment-3b")
        files = [l.split(" b/", 1)[1] for l in d["patch"].splitlines() if l.startswith("diff --git ")]
        tests = [f for f in files if "/tests/" in f or f.startswith("tests/") or f.split("/")[-1].startswith("test_")]
        if tests:
            raise SystemExit(f"{iid}: gold patch touches test files {tests}")
        out = EXP / "gold_patch" / f"{iid}.json"
        out.write_text(json.dumps({"instance_id": iid, "patch_id": "gold", "base_commit": d["base_commit"],
                                   "patch_source": "cache/dataset/swe_bench_verified.jsonl: patch (code only; test_patch not used)",
                                   "modified_files": files, "diff": d["patch"], "apply_method": None,
                                   "apply_status": "gold"}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(ids)} gold patches to {EXP / 'gold_patch'}")


if __name__ == "__main__":
    main()
