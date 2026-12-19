"""Tests for the progress-gate system (replay only; no network, no LLM)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from src.common import ROLES, load_config, quote_in_text, read_json, sha256_file, ROOT
from src.evaluate import metrics
from src.run import execute
from utilities.verification.validate import validate_receipt
from utilities.verification.validate_gate import validate

INPUTS = ROOT / "experiments" / "inputs"


def cfg_to(tmp_path, name, **over):
    cfg = load_config(f"config/{name}.yaml")
    cfg["output_dir"] = str(tmp_path / "runs")
    cfg["receipt"] = str(tmp_path / "receipt.json")
    cfg["gate_receipt"] = str(tmp_path / "gate_receipt.json")
    cfg["compute"] = str(tmp_path / "compute.json")
    cfg.update(over)
    return cfg


def by_id(res, kind="baseline", injection=None):
    out = {}
    for r in res["receipt"]["receipts"]:
        inj = r["run"]["injection"]
        if r["run"]["kind"] == kind and (inj or {}).get("name") == injection:
            out[r["instance_id"]] = r
    return out


def test_inputs_match_manifest():
    manifest = read_json(INPUTS / "manifest.json")["instances"]
    assert len(manifest) == 48
    for iid, roles in manifest.items():
        assert set(roles) == set(ROLES)
        for e in roles.values():
            assert sha256_file(INPUTS / iid / e["file"]) == e["sha256"]
            assert sha256_file(INPUTS / "store" / e["sha256"]) == e["sha256"]


def test_quote_match_modes():
    text = "keep  the attrs​ of x"
    assert not quote_in_text("keep the attrs of x", text, "exact")
    assert quote_in_text("keep the attrs of x", text, "normalized")
    assert not quote_in_text("drop the attrs", text, "normalized")


def test_smoke_decisions(tmp_path):
    res = execute(cfg_to(tmp_path, "smoke"))
    b = by_id(res)
    assert b["django__django-14434"]["action"] == "admit"
    assert b["django__django-13406"]["action"] == "handoff"
    assert b["django__django-10554"]["action"] == "handoff"
    assert b["django__django-10554"]["checker2"]["invariant"]["holds"] is False
    assert validate(tmp_path / "gate_receipt.json", strict=True) == []
    assert validate_receipt(read_json(tmp_path / "receipt.json"), strict=True) == []


def test_replay_is_deterministic(tmp_path):
    execute(cfg_to(tmp_path / "a", "smoke"))
    execute(cfg_to(tmp_path / "b", "smoke"))
    for name in ("receipt.json", "gate_receipt.json"):
        assert read_json(tmp_path / "a" / name) == read_json(tmp_path / "b" / name)
    assert (tmp_path / "a" / "runs" / "trace.jsonl").read_text() == (tmp_path / "b" / "runs" / "trace.jsonl").read_text()


@pytest.mark.parametrize("name,iid,expect", [
    ("missing_file", "django__django-14434", "admit"),
    ("corrupted_file", "django__django-14434", "admit"),
    ("hash_tamper", "django__django-13406", "handoff"),
    ("unrepairable_missing", "django__django-14434", "defer"),
    ("injected_regression", "django__django-14434", "handoff"),
])
def test_injections(tmp_path, name, iid, expect):
    cfg = cfg_to(tmp_path, "smoke", instances=[iid], injections=[{"name": name, "targets": [iid]}])
    rec = by_id(execute(cfg), "injection", name)[iid]
    assert rec["action"] == expect
    assert rec["run"]["injection"]["outcome"]["correct"] is True


def test_fail_closed_without_repair(tmp_path):
    iid = "django__django-14434"
    cfg = cfg_to(tmp_path, "smoke", instances=[iid], injections=[{"name": "missing_file", "targets": [iid]}],
                 repair={"max_attempts": 0})
    rec = by_id(execute(cfg), "injection", "missing_file")[iid]
    assert rec["action"] == "defer"
    assert rec["checker1"]["status"] == "not_run"


def test_validate_rejects_bad_receipt(tmp_path):
    execute(cfg_to(tmp_path, "smoke"))
    doc = read_json(tmp_path / "gate_receipt.json")
    bad = copy.deepcopy(doc)
    for r in bad["receipts"]:
        if r["instance_id"] == "django__django-10554":
            r["action"] = "admit"
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(bad))
    assert validate(p, strict=False)


def test_cpu_task_metrics_match_experiment_4b(tmp_path):
    cfg = cfg_to(tmp_path, "cpu")
    m = metrics(execute(cfg), cfg)
    # report labels (Astra, with the owner's override for pydata__xarray-6938): 23 drift / 25 aligned
    assert m["task"]["auroc"] == pytest.approx(0.9391, abs=1e-4)
    c = m["task"]["at_threshold"]
    assert (c["TP"], c["FP"], c["FN"], c["TN"]) == (23, 2, 0, 23)
    f = m["failure_injection"]
    assert f["detected"] == f["runs"] and f["correct"] == f["runs"]
    assert f["not_applicable"] == 13 and f["repair_success"] == f["repairable_runs"]
    assert m["policy"]["actions"] == {"admit": 21, "defer": 0, "handoff": 27}
    assert m["policy"]["main_label"]["false_admissions"] == []
    assert len(m["policy"]["main_label"]["false_rejections"]) == 4


# ---- course receipt schema (utilities/verification/validate.py, copied unchanged from the course) ----

def test_course_receipts_all_valid(tmp_path):
    cfg = cfg_to(tmp_path, "cpu")
    cfg.pop("receipt", None)
    res = execute(cfg)
    assert len(res["course_receipts"]) == 288
    for p in res["course_receipts"]:
        assert validate_receipt(read_json(Path(p) if Path(p).is_absolute() else ROOT / p), strict=True) == [], p


def test_course_receipt_deferred_decision_shape(tmp_path):
    iid = "django__django-14434"
    cfg = cfg_to(tmp_path, "smoke", instances=[iid], injections=[{"name": "unrepairable_missing", "targets": [iid]}])
    res = execute(cfg)
    p = next(p for p in res["course_receipts"] if p.endswith("__unrepairable_missing.json"))
    r = read_json(Path(p) if Path(p).is_absolute() else ROOT / p)
    assert validate_receipt(r, strict=True) == []
    assert [g["outcome"] for g in r["action_gates"]] == ["repair", "defer"]
    assert next(c for c in r["claims"] if c["claim_id"].endswith(":patch"))["claim_type"] == "deferred"
    assert any(c["unavailable"] for c in r["checker_results"])
    assert r["failures_injected"]


def test_course_validator_rejects_act_without_obligations(tmp_path):
    execute(cfg_to(tmp_path, "smoke"))
    r = read_json(tmp_path / "receipt.json")
    for g in r["action_gates"]:
        if g["outcome"] == "hand_off":
            g["outcome"] = "act"
    assert validate_receipt(r, strict=True)
