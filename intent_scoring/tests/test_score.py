import csv
import json
from pathlib import Path

import pytest

from intent_scoring import cli
from intent_scoring.score import amb_differ, compute

SPEC = {"spec_sha256": "s", "prompt_version": "intent-spec-v6", "items": [
    {"id": "FIX-1", "type": "FIX", "weight": 2, "expects": "change"},
    {"id": "PRES-1", "type": "PRES", "weight": 1, "expects": "keep"},
    {"id": "AMB-1", "type": "AMB", "weight": 1, "expects": "compare", "options": ["x", "y"]},
]}


def grade(fix, pres, choice, overall=0.9, intent="ia", status="ok", flags=()):
    return {"status": status, "prompt_version": "intent-grade-v3", "variant": None,
            "inputs": {"spec_sha256": "s", "intent_sha256": intent},
            "items": [{"id": "FIX-1", "score": fix, "basis": "stated", "flags": list(flags)},
                      {"id": "PRES-1", "score": pres, "basis": "untouched", "flags": []}],
            "ambiguities": [{"id": "AMB-1", "choice": choice}],
            "overall": {"score": overall, "reason": ""}, "flags": list(flags),
            "low_coverage": False, "counts": {"not_mentioned": 0, "untouched": 1}}


ALIGN = {"inputs": {"intent_a_sha256": "ia", "intent_b_sha256": "ib"},
         "comparison": {"verdict": "gold_more_aligned",
                        "gold": {"alignment": "aligned"},
                        "candidate": {"alignment": "partially_aligned"}}}


@pytest.mark.parametrize("a, b, d", [("1", "1", 0), ("unclear", "unclear", 0),
                                     ("1", "2", 1), ("1", "unclear", 1)])
def test_amb_differ(a, b, d):
    assert amb_differ(a, b) == d


def test_signals_by_hand():
    grades = {"A": grade(1.0, 1.0, "1", 0.9, "ia"), "B": grade(0.5, 1.0, "2", 0.6, "ib")}
    r = compute(SPEC, grades, {"A": "gold", "B": "candidate"}, ALIGN)
    # scored: FIX w2 |1-0.5| = 1.0, PRES 0; AMB differs: +1. Total weight 2+1+1.
    assert r["intent_disagreement"] == pytest.approx((1.0 + 1) / 4)
    assert r["disagreement_no_amb"] == pytest.approx(1.0 / 3)
    assert r["gold_intent_score"] == pytest.approx(1.0)
    assert r["cand_intent_score"] == pytest.approx((2 * 0.5 + 1) / 3)
    assert r["signed_gap"] == pytest.approx(1 - 2 / 3) and r["intent_gap"] == r["signed_gap"]
    assert r["holistic_gap"] == pytest.approx(0.3)
    assert r["ordinal_baseline"] == 0.5 and r["old_verdict_flag"] == 1


def test_roles_follow_the_key():
    grades = {"A": grade(1.0, 1.0, "1", intent="ia"), "B": grade(0.5, 1.0, "1", intent="ib")}
    r = compute(SPEC, grades, {"A": "candidate", "B": "gold"}, ALIGN)
    assert r["roles"] == {"gold": "B", "candidate": "A"}
    assert r["signed_gap"] < 0                     # gold (B) scored lower
    assert r["ordinal_baseline"] == 0.5           # baseline comes from the old verdict's roles


@pytest.mark.parametrize("mutate, error", [
    (lambda g: g["B"].update(status="invalid"), "grade B is not ok"),
    (lambda g: g["B"]["inputs"].update(spec_sha256="other"), "different checklist"),
    (lambda g: g["B"]["inputs"].update(intent_sha256="zz"), "different intent"),
    (lambda g: g["B"].update(prompt_version="intent-grade-v2"), "different grading prompts"),
    (lambda g: g["B"].update(variant="run2"), "different runs"),
])
def test_invalid_inputs(mutate, error):
    grades = {"A": grade(1, 1, "1", intent="ia"), "B": grade(1, 1, "1", intent="ib")}
    mutate(grades)
    r = compute(SPEC, grades, {"A": "gold", "B": "candidate"}, ALIGN)
    assert r["status"] == "invalid" and any(error in e for e in r["errors"])


def test_bad_key_is_rejected():
    grades = {"A": grade(1, 1, "1", intent="ia"), "B": grade(1, 1, "1", intent="ib")}
    assert compute(SPEC, grades, {"A": "gold", "B": "gold"}, ALIGN)["status"] == "invalid"


def test_cli_score_and_table(tmp_path):
    out = tmp_path / "out" / "intent_scoring" / "x"
    out.mkdir(parents=True)
    (out / "intent_spec.json").write_text(json.dumps({**SPEC, "status": "ok"}))
    (out / "grade_A.json").write_text(json.dumps(grade(1.0, 1.0, "1", intent="ia")))
    (out / "grade_B.json").write_text(json.dumps(grade(0.5, 1.0, "2", intent="ib")))
    packs = tmp_path / "packs" / "x"
    packs.mkdir(parents=True)
    (packs / "key.json").write_text(json.dumps({"A": "gold", "B": "candidate"}))
    comp = tmp_path / "comp" / "x"
    comp.mkdir(parents=True)
    (comp / "alignment_m_high_problem_only.json").write_text(json.dumps(ALIGN))
    labels = tmp_path / "labels.csv"
    labels.write_text("instance_id,drift,drift_detectable,dev_tests_fail\nx,yes,yes,no\n")

    assert cli.main(["score", "x", "--outputs", str(tmp_path / "out"), "--packs",
                     str(tmp_path / "packs"), "--comparisons", str(tmp_path / "comp")]) == 0
    saved = json.loads((out / "intent_scores.json").read_text())
    assert saved["status"] == "ok" and saved["old_verdict"] == "gold_more_aligned"

    target = tmp_path / "scores.csv"
    assert cli.main(["table", "x", "--outputs", str(tmp_path / "out"), "--labels", str(labels),
                     "--csv", str(target)]) == 0
    row = next(csv.DictReader(target.open()))
    assert row["drift"] == "yes" and float(row["intent_disagreement"]) == pytest.approx(0.5)
