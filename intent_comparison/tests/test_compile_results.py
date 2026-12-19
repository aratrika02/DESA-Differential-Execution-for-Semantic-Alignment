from __future__ import annotations

import csv
import hashlib
import json

import pytest

from intent_comparison.compile_results import (
    compile_alignment,
    compile_all,
    load_batch,
    main,
)


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fixture(tmp_path):
    outputs = tmp_path / "outputs"
    instance = "repo__project-1"
    pack_dir = outputs / "packs" / instance
    comparison_dir = outputs / "intent_comparison" / instance
    intents = {"A": "Intent extracted from A.", "B": "Intent extracted from B."}

    _write_json(
        pack_dir / "key.json",
        {"instance_id": instance, "A": "candidate", "B": "gold"},
    )
    for arm in ("A", "B"):
        _write_json(
            pack_dir / f"intent_{arm.lower()}_model_high.json",
            {
                "instance_id": instance,
                "anonymous_patch": arm,
                "intent": intents[arm],
            },
        )

    alignment_path = comparison_dir / "alignment_model_high_problem_only.json"
    _write_json(
        alignment_path,
        {
            "instance_id": instance,
            "inputs": {
                "intent_a_sha256": _digest(intents["A"]),
                "intent_b_sha256": _digest(intents["B"]),
            },
            "comparison": {
                "verdict": "gold_more_aligned",
                "gold": {"anonymous_arm": "B"},
                "candidate": {"anonymous_arm": "A"},
                "reason": "Gold covers the reported behavior more directly.",
            },
        },
    )
    return outputs, alignment_path, intents


def test_compile_alignment_maps_anonymous_intents_to_roles(tmp_path):
    outputs, path, intents = _fixture(tmp_path)
    row = compile_alignment(path, outputs)

    assert row.instance_id == "repo__project-1"
    assert row.gold_pack_intent == intents["B"]
    assert row.candidate_pack_intent == intents["A"]
    assert row.intent_alignment_result == "gold_more_aligned"
    assert "reported behavior" in row.intent_alignment_reasoning


def test_compile_alignment_uses_hashes_to_select_exact_run(tmp_path):
    outputs, path, intents = _fixture(tmp_path)
    _write_json(
        outputs / "packs/repo__project-1/intent_a_other_model.json",
        {
            "instance_id": "repo__project-1",
            "anonymous_patch": "A",
            "intent": "A different extraction that was not aligned.",
        },
    )

    assert compile_alignment(path, outputs).candidate_pack_intent == intents["A"]


def test_compile_alignment_rejects_key_mismatch(tmp_path):
    outputs, path, _ = _fixture(tmp_path)
    record = json.loads(path.read_text(encoding="utf-8"))
    record["comparison"]["gold"]["anonymous_arm"] = "A"
    path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(ValueError, match="disagrees with key.json"):
        compile_alignment(path, outputs)


def test_main_writes_requested_csv(tmp_path):
    outputs, _, _ = _fixture(tmp_path)
    destination = tmp_path / "compiled.csv"

    assert main(["--outputs", str(outputs), "--output", str(destination)]) == 0
    with destination.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert rows[0]["instance_id"] == "repo__project-1"
    assert list(rows[0]) == [
        "instance_id",
        "gold_pack_intent",
        "candidate_pack_intent",
        "intent_alignment_result",
        "intent_alignment_reasoning",
    ]


def test_compile_all_requires_alignment_documents(tmp_path):
    with pytest.raises(ValueError, match="no alignment files found"):
        compile_all(tmp_path / "outputs")


def test_load_batch_ignores_comments_and_blank_lines(tmp_path):
    batch = tmp_path / "batch_01.txt"
    batch.write_text(
        "# first batch\n\nrepo__project-1  # ready\nrepo__project-2\n",
        encoding="utf-8",
    )

    assert load_batch(batch) == ["repo__project-1", "repo__project-2"]


def test_load_batch_rejects_duplicate_instance_ids(tmp_path):
    batch = tmp_path / "batch.txt"
    batch.write_text("repo__project-1\nrepo__project-1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate instance ID"):
        load_batch(batch)


def test_batch_mode_writes_named_output(tmp_path):
    outputs, _, _ = _fixture(tmp_path)
    batch = tmp_path / "batch_01_intent.txt"
    batch.write_text("repo__project-1\n", encoding="utf-8")

    assert main(["--outputs", str(outputs), "--batch", str(batch)]) == 0
    destination = outputs / "intent_alignment_compiled_batch_01_intent.csv"
    with destination.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["instance_id"] for row in rows] == ["repo__project-1"]


def test_batch_mode_reports_instances_without_alignments(tmp_path, capsys):
    outputs, _, _ = _fixture(tmp_path)
    batch = tmp_path / "batch.txt"
    batch.write_text("repo__missing-2\n", encoding="utf-8")

    assert main(["--outputs", str(outputs), "--batch", str(batch)]) == 1
    assert "repo__missing-2" in capsys.readouterr().err
