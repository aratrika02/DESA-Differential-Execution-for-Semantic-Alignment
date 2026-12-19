"""Check every candidate patch in the population: missing, empty, or real code change.

Reads cache/<submission>/logs/<id>/patch.diff for each ID in
failed_patch_categories.csv and writes patch_check.csv. Does not edit
exclusions.csv; copy the rows you decide to drop there yourself.

status:
  missing      no patch.diff fetched
  empty        patch.diff has no file diffs (0 bytes or whitespace only)
  scratch_only every changed file is a new file at the repo root (reproduce.py etc.)
  binary       the diff contains a binary file
  ok           changes at least one existing or non-root file

    python experiment-1/exp_population/check_patches.py
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOGS = ROOT / "cache" / "20241029_OpenHands-CodeAct-2.1-sonnet-20241022" / "logs"
HEADER = re.compile(r"^diff --git a/(\S+) b/(\S+)")


def check(path: Path) -> dict:
    if not path.exists():
        return {"status": "missing"}
    text = path.read_text(encoding="utf-8", errors="replace")
    files, new, binary = [], set(), False
    current = None
    for line in text.splitlines():
        m = HEADER.match(line)
        if m:
            current = m.group(2)
            files.append(current)
        elif line.startswith("new file mode") and current:
            new.add(current)
        elif line.startswith("Binary files") or line.startswith("GIT binary patch"):
            binary = True
    added = sum(1 for l in text.splitlines() if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in text.splitlines() if l.startswith("-") and not l.startswith("---"))
    real = [f for f in files if not (f in new and "/" not in f)]
    if not files:
        status = "empty"
    elif binary:
        status = "binary"
    elif not real:
        status = "scratch_only"
    else:
        status = "ok"
    return {"status": status, "bytes": len(text.encode()), "files": len(files),
            "real_files": len(real), "added": added, "removed": removed,
            "changed_files": ";".join(files)}


def main() -> int:
    with (HERE / "failed_patch_categories.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    cols = ["instance_id", "category", "status", "bytes", "files", "real_files",
            "added", "removed", "changed_files"]
    out = []
    for r in rows:
        rec = {"instance_id": r["instance_id"], "category": r["category"],
               **check(LOGS / r["instance_id"] / "patch.diff")}
        out.append({c: rec.get(c, "") for c in cols})
    with (HERE / "patch_check.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=cols)
        writer.writeheader()
        writer.writerows(out)
    counts = Counter(r["status"] for r in out)
    print("status:", dict(sorted(counts.items())))
    for r in out:
        if r["status"] not in ("ok", "missing"):
            print(f"  {r['status']:<13} {r['instance_id']}  ({r['changed_files'] or 'no files'})")
    print(f"wrote {HERE / 'patch_check.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
