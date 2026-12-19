"""Write batches/batch_categories.csv: batch, instance_id, category (a / b / c).

Reads batches/batch_*.txt and the category of each instance from
failed_patch_categories.csv:
    a = A_F2P_only   (fails only the FAIL_TO_PASS tests)
    b = B_P2P_only   (fails only the PASS_TO_PASS tests)
    c = C_both       (fails both)
Rows are sorted by batch, then instance_id.

    python experiment-1/exp_population/batch_categories.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LETTER = {"A_F2P_only": "a", "B_P2P_only": "b", "C_both": "c"}


def main() -> int:
    with (HERE / "failed_patch_categories.csv").open(encoding="utf-8") as handle:
        category = {r["instance_id"]: r["category"] for r in csv.DictReader(handle)}

    rows = []
    for path in sorted((HERE / "batches").glob("batch_*.txt")):
        for iid in sorted(l.strip() for l in path.open(encoding="utf-8") if l.strip()):
            if iid not in category:
                print(f"{iid} ({path.name}) has no category", file=sys.stderr)
                return 1
            rows.append({"batch": path.stem, "instance_id": iid,
                         "category": LETTER[category[iid]]})

    out = HERE / "batches" / "batch_categories.csv"
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["batch", "instance_id", "category"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} row(s) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
