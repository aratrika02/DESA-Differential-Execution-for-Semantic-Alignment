"""A separate, answer-safe cache for SWE-bench issue text and hints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable


DATASET_NAME = "princeton-nlp/SWE-bench_Verified"
DATASET_SPLIT = "test"
ISSUE_FIELDS = ("instance_id", "problem_statement", "hints_text")


class IssueNotFound(Exception):
    pass


def sanitise_issue_row(row: dict) -> dict:
    """Retain issue prose only; never cache patches, tests, or answer fields."""
    clean = {field: row.get(field, "") for field in ISSUE_FIELDS}
    if not clean["instance_id"]:
        raise ValueError("dataset row has no instance_id")
    for field in ("problem_statement", "hints_text"):
        clean[field] = clean[field] or ""
        if not isinstance(clean[field], str):
            clean[field] = str(clean[field])
    return clean


def read_issue_rows(path: Path) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    if not path.exists():
        return rows
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = sanitise_issue_row(json.loads(line))
            except (json.JSONDecodeError, ValueError) as exc:
                raise ValueError(f"invalid issue cache row {path}:{line_number}: {exc}") from exc
            rows[row["instance_id"]] = row
    return rows


def write_issue_rows(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = sorted(
        (sanitise_issue_row(row) for row in rows),
        key=lambda row: row["instance_id"],
    )
    with path.open("w", encoding="utf-8") as handle:
        for row in clean:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_issue(instance_id: str, path: Path, require_hints: bool = True) -> dict:
    row = read_issue_rows(path).get(instance_id)
    if row is None:
        raise IssueNotFound(
            f"{instance_id} is absent from {path}. Run:\n"
            f"  python -m intent_comparison.cli cache-issues {instance_id}"
        )
    if require_hints and "hints_text" not in row:
        raise IssueNotFound(f"{path} does not contain hints_text for {instance_id}")
    return row


def cache_from_hub(path: Path, instance_ids: list[str] | None = None) -> int:
    """Fetch issue prose from Hugging Face and merge it into the separate cache."""
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "the datasets package is required; install input/requirements.txt"
        ) from exc

    wanted = set(instance_ids or [])
    existing = read_issue_rows(path)
    # Keep Hugging Face's downloaded artifacts beside this comparison cache.
    # This avoids mutating the user's global cache and makes the pipeline
    # self-contained inside the project.
    hub_cache = path.parent / "huggingface"
    hub_cache.mkdir(parents=True, exist_ok=True)
    try:
        dataset = load_dataset(
            DATASET_NAME,
            split=DATASET_SPLIT,
            cache_dir=str(hub_cache),
        )
    except Exception as exc:  # datasets exposes several transport/cache errors
        raise RuntimeError(f"failed to load {DATASET_NAME}: {exc}") from exc
    found: set[str] = set()
    for raw in dataset:
        instance_id = raw.get("instance_id")
        if wanted and instance_id not in wanted:
            continue
        clean = sanitise_issue_row(raw)
        existing[instance_id] = clean
        found.add(instance_id)

    missing = wanted - found
    if missing:
        raise IssueNotFound(
            f"instance(s) not found in {DATASET_NAME}: {', '.join(sorted(missing))}"
        )
    write_issue_rows(path, existing.values())
    return len(found)
