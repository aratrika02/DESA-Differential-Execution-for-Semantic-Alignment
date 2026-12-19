"""Build experiment D's input records: experiment C's record + the candidate's static-analysis pack.

For each instance in experiment-2/exp_population/batches/batch_*.txt:
    outputs/reasoning_patch_inputs/<id>.json      experiment C's record (problem statement,
                                                   specs, R001..., FINAL, cleaned patch, base code)
  + static_evidence                                the CANDIDATE's evidence pack from step 2 of
                                                   the intent analysis, outputs/packs/<id>/pack_<a|b>.json,
                                                   unchanged. key.json is read only to pick the
                                                   candidate arm; the gold pack and
                                                   comparison_context.json are never read.
  -> outputs/reasoning_evidence_inputs/<id>.json

Checks: every production file in the candidate patch appears in the pack, and every line the
pack's symbol diffs add appears among the patch's added lines (a symbol-level diff can show a
moved, unchanged line as added; such lines are listed as notes, not failures).
If any instance fails, nothing is written.

Usage (from the SDSL root):
    python experiment-2/reasoning_evidence/build_evidence_inputs.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]           # experiment-2/
ROOT = EXP.parent                                   # SDSL/
BATCHES = EXP / "exp_population" / "batches"
C_INPUTS = EXP / "outputs" / "reasoning_patch_inputs"
PACKS = ROOT / "outputs" / "packs"
ARTIFACTS = EXP / "candidate_artifacts"
OUT = EXP / "outputs" / "reasoning_evidence_inputs"


def added_lines(diff: str) -> set[str]:
    return {l[1:].strip() for l in diff.splitlines()
            if l.startswith("+") and not l.startswith("+++") and l[1:].strip()}


def main() -> int:
    ids = []
    for path in sorted(BATCHES.glob("batch_*.txt")):
        ids += [line.strip() for line in path.open() if line.strip()]

    records, failed = {}, {}
    for iid in ids:
        record = json.loads((C_INPUTS / f"{iid}.json").read_text(encoding="utf-8"))
        key = json.loads((PACKS / iid / "key.json").read_text(encoding="utf-8"))
        arm = {"candidate": None}
        for label in ("A", "B"):
            if key.get(label) == "candidate":
                arm["candidate"] = label
        if arm["candidate"] is None:
            failed[iid] = ["key.json names no candidate arm"]
            continue
        pack_path = PACKS / iid / f"pack_{arm['candidate'].lower()}.json"
        raw = pack_path.read_bytes()
        pack = json.loads(raw)

        patch = (ARTIFACTS / iid / "patch.diff").read_text(encoding="utf-8", errors="replace")
        patch_files = set(re.findall(r"^diff --git a/(\S+) b/", patch, re.M))
        pack_files, pack_added = set(), set()
        for change in pack.get("source_changes", []):
            for d in change.get("before_definitions", []) + change.get("after_definitions", []):
                if d.get("file"):
                    pack_files.add(d["file"])
            pack_added |= added_lines(change.get("unified_diff", ""))
        for k in ("file_changes", "changed_artifacts", "file_level_changes"):
            for x in pack.get(k, []):
                if x.get("path"):
                    pack_files.add(x["path"])
        not_covered = sorted(patch_files - pack_files)
        unmatched = sorted(pack_added - added_lines(patch))
        if not_covered:
            failed[iid] = [f"patch files not in the candidate pack: {not_covered}"]
            continue

        record["static_evidence"] = pack
        record["static_evidence_source"] = {
            "pack": str(pack_path.relative_to(ROOT)), "arm": arm["candidate"],
            "sha256": hashlib.sha256(raw).hexdigest(), "pack_version": pack.get("pack_version"),
            "notes": [f"pack diff line not among patch added lines (moved code?): {l!r}" for l in unmatched],
        }
        records[iid] = record
        size = len(json.dumps(pack, indent=2, sort_keys=True))
        note = f"  note: {len(unmatched)} moved line(s)" if unmatched else ""
        print(f"{iid:28} pack_{arm['candidate'].lower()}  ~{size // 4000}k tokens{note}")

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
