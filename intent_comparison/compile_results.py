"""Compile extracted intents and alignment judgments into one table.

The alignment files identify the exact anonymous A/B intent texts they used by
SHA-256. This module resolves those hashes against the saved intent extraction
files, then uses ``key.json`` to translate A/B back to gold/candidate.

Run from the repository root:

    python -m intent_comparison.compile_results
    python -m intent_comparison.compile_results --batch seeds/batch_01_intent.txt
    python -m intent_comparison.compile_results --format json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TextIO


@dataclass(frozen=True)
class CompiledResult:
    instance_id: str
    gold_pack_intent: str
    candidate_pack_intent: str
    intent_alignment_result: str
    intent_alignment_reasoning: str


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return value


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_intents(pack_dir: Path, instance_id: str) -> dict[tuple[str, str], str]:
    """Index saved intent text by (anonymous arm, text hash)."""
    intents: dict[tuple[str, str], str] = {}
    for path in sorted(pack_dir.glob("intent_*.json")):
        record = _read_json(path)
        if record.get("instance_id") != instance_id:
            raise ValueError(
                f"{path} belongs to {record.get('instance_id')!r}, "
                f"expected {instance_id!r}"
            )
        arm = record.get("anonymous_patch")
        intent = record.get("intent")
        if arm not in {"A", "B"}:
            raise ValueError(f"{path} has invalid anonymous_patch {arm!r}")
        if not isinstance(intent, str) or not intent.strip():
            raise ValueError(f"{path} has no non-empty intent")
        intents[(arm, _digest(intent))] = intent
    return intents


def _load_key(pack_dir: Path, instance_id: str) -> dict[str, str]:
    path = pack_dir / "key.json"
    key = _read_json(path)
    if key.get("instance_id") != instance_id:
        raise ValueError(
            f"{path} belongs to {key.get('instance_id')!r}, expected {instance_id!r}"
        )
    if {key.get("A"), key.get("B")} != {"gold", "candidate"}:
        raise ValueError(f"{path} does not map A/B to gold/candidate")
    return {"A": key["A"], "B": key["B"]}


def _required_string(value: dict, field: str, path: Path) -> str:
    result = value.get(field)
    if not isinstance(result, str) or not result.strip():
        raise ValueError(f"{path} has no non-empty {field}")
    return result


def compile_alignment(alignment_path: Path, outputs: Path) -> CompiledResult:
    alignment = _read_json(alignment_path)
    instance_id = _required_string(alignment, "instance_id", alignment_path)
    pack_dir = outputs / "packs" / instance_id
    key = _load_key(pack_dir, instance_id)
    intents = _load_intents(pack_dir, instance_id)

    inputs = alignment.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError(f"{alignment_path} has no inputs object")

    anonymous_intents: dict[str, str] = {}
    for arm in ("A", "B"):
        hash_field = f"intent_{arm.lower()}_sha256"
        digest = _required_string(inputs, hash_field, alignment_path)
        try:
            anonymous_intents[arm] = intents[(arm, digest)]
        except KeyError as exc:
            raise ValueError(
                f"could not find the {arm} intent used by {alignment_path}; "
                f"expected SHA-256 {digest} under {pack_dir}"
            ) from exc

    role_to_arm = {role: arm for arm, role in key.items()}
    comparison = alignment.get("comparison")
    if not isinstance(comparison, dict):
        raise ValueError(f"{alignment_path} has no comparison object")

    for role in ("gold", "candidate"):
        role_result = comparison.get(role)
        if not isinstance(role_result, dict):
            raise ValueError(f"{alignment_path} has no comparison.{role} object")
        if role_result.get("anonymous_arm") != role_to_arm[role]:
            raise ValueError(
                f"{alignment_path} disagrees with key.json about the {role} arm"
            )

    return CompiledResult(
        instance_id=instance_id,
        gold_pack_intent=anonymous_intents[role_to_arm["gold"]],
        candidate_pack_intent=anonymous_intents[role_to_arm["candidate"]],
        intent_alignment_result=_required_string(
            comparison, "verdict", alignment_path
        ),
        intent_alignment_reasoning=_required_string(
            comparison, "reason", alignment_path
        ),
    )


def load_batch(path: Path) -> list[str]:
    """Read instance IDs from a batch file, ignoring comments and blank lines."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"could not read batch file {path}: {exc}") from exc

    instance_ids: list[str] = []
    seen: set[str] = set()
    for line_number, raw_line in enumerate(lines, 1):
        instance_id = raw_line.partition("#")[0].strip()
        if not instance_id:
            continue
        if instance_id in seen:
            raise ValueError(
                f"duplicate instance ID {instance_id!r} in {path}:{line_number}"
            )
        seen.add(instance_id)
        instance_ids.append(instance_id)

    if not instance_ids:
        raise ValueError(f"batch file contains no instance IDs: {path}")
    return instance_ids


def compile_all(
    outputs: Path, instance_ids: list[str] | None = None
) -> list[CompiledResult]:
    root = outputs / "intent_comparison"
    if instance_ids is None:
        paths = sorted(root.glob("*/alignment_*.json"))
    else:
        paths = []
        missing = []
        for instance_id in instance_ids:
            matches = sorted((root / instance_id).glob("alignment_*.json"))
            if matches:
                paths.extend(matches)
            else:
                missing.append(instance_id)
        if missing:
            raise ValueError(
                "no alignment files found for batch instance(s): "
                + ", ".join(missing)
            )
    if not paths:
        raise ValueError(f"no alignment files found under {root}")
    return [compile_alignment(path, outputs) for path in paths]


def _write_csv(rows: list[CompiledResult], stream: TextIO) -> None:
    fieldnames = list(CompiledResult.__dataclass_fields__)
    writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(asdict(row) for row in rows)


def _write_json(rows: list[CompiledResult], stream: TextIO) -> None:
    json.dump([asdict(row) for row in rows], stream, indent=2, ensure_ascii=False)
    stream.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--outputs", type=Path, default=Path("outputs"),
        help="root containing packs/ and intent_comparison/ (default: outputs)",
    )
    parser.add_argument(
        "--output", type=Path,
        help="destination file (default: outputs/intent_alignment_compiled.<format>)",
    )
    parser.add_argument(
        "--batch", type=Path,
        help="compile only instance IDs listed in this batch file",
    )
    parser.add_argument("--format", choices=("csv", "json"), default="csv")
    args = parser.parse_args(argv)

    try:
        instance_ids = load_batch(args.batch) if args.batch else None
        rows = compile_all(args.outputs, instance_ids)
        suffix = f"_{args.batch.stem}" if args.batch else ""
        destination = args.output or (
            args.outputs / f"intent_alignment_compiled{suffix}.{args.format}"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w", encoding="utf-8", newline="") as stream:
            if args.format == "csv":
                _write_csv(rows, stream)
            else:
                _write_json(rows, stream)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(f"wrote {len(rows)} row(s) to {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
