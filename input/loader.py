"""Stage 0 -- input.

Turns (instance_id, submission) into an `Instance`.

Two sources:

    dataset row      princeton-nlp/SWE-bench_Verified, split "test"
    candidate patch  cache/<submission>/logs/<instance_id>/patch.diff
                     (fetched by scripts/fetch_artifacts.sh)

THE FIREWALL
------------
The dataset row contains `test_patch`, `FAIL_TO_PASS` and `PASS_TO_PASS`.
Those tell you which tests the correct fix makes pass -- i.e. the answer.  If
they reach any analyser or LLM judge, every result downstream is worthless.

We drop them at the *disk* boundary, not just in memory: the local dataset
cache written by `scripts/cache_dataset.py` never contains them.  So even if
someone later reads the cache directly, the answer is not there to leak.
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import FORBIDDEN_DATASET_FIELDS, Instance

DATASET_NAME = "princeton-nlp/SWE-bench_Verified"
DATASET_SPLIT = "test"

# Fields we keep from the dataset row.  Anything not listed is dropped.
KEPT_DATASET_FIELDS = ("instance_id", "repo", "base_commit", "patch", "problem_statement")


class InstanceNotFound(Exception):
    pass


class ArtifactMissing(Exception):
    pass


def sanitise_row(row: dict) -> dict:
    """Keep only the allowed fields.  Raise if a forbidden field survives.

    Belt and braces: we filter by an allow-list, then assert the deny-list is
    empty.  If SWE-bench adds a new answer-revealing field, the allow-list
    already excludes it.
    """
    clean = {k: row[k] for k in KEPT_DATASET_FIELDS if k in row}
    leaked = FORBIDDEN_DATASET_FIELDS & set(clean)
    if leaked:
        raise AssertionError(f"firewall breach: forbidden fields present {sorted(leaked)}")
    return clean


# --------------------------------------------------------------------------
# dataset access
# --------------------------------------------------------------------------

def dataset_cache_path(cache_dir: Path) -> Path:
    return Path(cache_dir) / "dataset" / "swe_bench_verified.jsonl"


def load_row_from_cache(instance_id: str, cache_dir: Path) -> dict | None:
    path = dataset_cache_path(cache_dir)
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("instance_id") == instance_id:
                return row
    return None


def load_row_from_hub(instance_id: str) -> dict:
    """Fall back to downloading the dataset.  Needs network + `datasets`."""
    try:
        from datasets import load_dataset
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise InstanceNotFound(
            f"{instance_id} is not in the local cache and the `datasets` package "
            "is not installed. Run: pip install datasets, then "
            "python -m input.scripts.cache_dataset"
        ) from exc

    data = load_dataset(DATASET_NAME, split=DATASET_SPLIT)
    for row in data:
        if row["instance_id"] == instance_id:
            return sanitise_row(row)
    raise InstanceNotFound(f"{instance_id} not in {DATASET_NAME}")


def load_row(instance_id: str, cache_dir: Path) -> dict:
    row = load_row_from_cache(instance_id, cache_dir)
    if row is None:
        row = load_row_from_hub(instance_id)
    return sanitise_row(row)


# --------------------------------------------------------------------------
# candidate patch
# --------------------------------------------------------------------------

def candidate_patch_path(instance_id: str, submission: str, cache_dir: Path) -> Path:
    """Matches the layout written by scripts/fetch_artifacts.sh."""
    return Path(cache_dir) / submission / "logs" / instance_id / "patch.diff"


def load_candidate_patch(instance_id: str, submission: str, cache_dir: Path) -> str:
    path = candidate_patch_path(instance_id, submission, cache_dir)
    if not path.exists():
        raise ArtifactMissing(
            f"no candidate patch at {path}\n"
            f"run: scripts/fetch_artifacts.sh {instance_id}"
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise ArtifactMissing(f"candidate patch at {path} is empty")
    return text


# --------------------------------------------------------------------------
# public entry point
# --------------------------------------------------------------------------

def load_instance(
    instance_id: str,
    submission: str,
    cache_dir: Path | str = "cache",
) -> Instance:
    """Build an Instance.  This is the only way into the layer."""
    cache_dir = Path(cache_dir)
    row = load_row(instance_id, cache_dir)
    candidate_patch = load_candidate_patch(instance_id, submission, cache_dir)

    return Instance(
        instance_id=row["instance_id"],
        repo=row["repo"],
        base_commit=row["base_commit"],
        gold_patch=row["patch"],
        candidate_patch=candidate_patch,
        candidate_submission=submission,
        problem_statement=row.get("problem_statement", ""),
    )
