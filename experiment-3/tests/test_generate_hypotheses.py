import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

from generate_hypotheses import validate  # noqa: E402

CFG = {"min_hypotheses": 1, "max_hypotheses": 5, "prior_sum_tolerance": 0.01}


def h(i, p, d="behavior"):
    return {"id": f"H{i}", "description": d, "prior": p}


def test_valid_and_normalized():
    errors, out = validate({"hypotheses": [h(1, 0.6), h(2, 0.395)]}, CFG)
    assert errors == []
    assert abs(sum(x["prior"] for x in out) - 1) < 1e-12
    assert out[0]["prior_raw"] == 0.6


def test_single_hypothesis():
    errors, out = validate({"hypotheses": [h(1, 1.0)]}, CFG)
    assert errors == [] and out[0]["prior"] == 1.0


def test_sum_outside_tolerance():
    errors, _ = validate({"hypotheses": [h(1, 0.6), h(2, 0.6)]}, CFG)
    assert errors and "sum" in errors[0]


def test_too_many():
    errors, _ = validate({"hypotheses": [h(i, 1 / 6) for i in range(1, 7)]}, CFG)
    assert any("allowed" in e for e in errors)


def test_zero_prior_duplicate_ids_empty_description():
    assert validate({"hypotheses": [h(1, 0.0), h(2, 1.0)]}, CFG)[0]
    assert validate({"hypotheses": [h(1, 0.5), h(1, 0.5)]}, CFG)[0]
    assert validate({"hypotheses": [h(1, 1.0, d=" ")]}, CFG)[0]


def test_not_json_or_empty():
    assert validate(None, CFG)[0]
    assert validate({"hypotheses": []}, CFG)[0]
