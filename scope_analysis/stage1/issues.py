"""Issue text for Stage 1, cached without any patch or test information.

The general dataset cache (`cache/dataset/swe_bench_verified.jsonl`) carries
the gold patch in its `patch` field, and the intent-comparison cache carries
maintainer hints.  Stage 1 reads neither.  `build_issue_cache` copies an
allow-list of fields into `cache/scope/issues.jsonl`; that is the only issue
source Stage 1 opens.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

from .schema import IssueRecord

ISSUE_FIELDS = ("instance_id", "repo", "base_commit", "problem_statement")
DEFAULT_ISSUE_CACHE = Path("cache") / "scope" / "issues.jsonl"


class IssueNotFound(Exception):
    pass


def sanitise(row: dict) -> dict:
    """Keep the allow-listed fields only."""
    clean = {field: row.get(field, "") or "" for field in ISSUE_FIELDS}
    missing = [field for field in ISSUE_FIELDS if not clean[field]]
    if missing:
        raise ValueError(f"issue row lacks {missing}")
    return clean


def build_issue_cache(dataset_path: Path, out_path: Path = DEFAULT_ISSUE_CACHE,
                      instance_ids: Iterable[str] | None = None) -> int:
    """One-off setup step, run OUTSIDE Stage 1.

    Reads the general dataset cache (which contains patches) and writes only
    issue fields.  Stage 1 itself never opens `dataset_path`.
    """
    wanted = set(instance_ids) if instance_ids else None
    rows = []
    with Path(dataset_path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if wanted is None or row.get("instance_id") in wanted:
                rows.append(sanitise(row))
    rows.sort(key=lambda r: r["instance_id"])
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


def load_issue(instance_id: str, path: Path = DEFAULT_ISSUE_CACHE) -> IssueRecord:
    path = Path(path)
    if not path.exists():
        raise IssueNotFound(
            f"no Stage 1 issue cache at {path}. Build it once with:\n"
            "  python -m scope_analysis.cli issues-cache"
        )
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if row.get("instance_id") == instance_id:
                    return IssueRecord(**sanitise(row))
    raise IssueNotFound(f"{instance_id} is not in {path}; rebuild the issue cache")


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
