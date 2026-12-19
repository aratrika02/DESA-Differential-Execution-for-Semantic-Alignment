"""Tests for the report replay (CPU, no network, no LLM call)."""
from __future__ import annotations

import csv
import json
import shutil

import pytest

from src.common import ROOT, read_json, sha256_file
from src.replay import desa, llm_replay, manifest, report

DEV3 = ["django__django-14404", "django__django-14434", "pydata__xarray-6938"]


@pytest.fixture(scope="module")
def full():
    res = report.compute()
    return res, report.checks(res)


def test_every_report_number_reproduces(full):
    _, table = full
    bad = [c for c in table if c["status"] in ("differs", "missing")
           and not c["path"].startswith("gate.")]            # gate numbers: checked in test_gate.py / evaluate
    assert not bad, bad


def test_known_differences_are_the_listed_ones(full):
    _, table = full
    assert [c["id"] for c in table if c["status"] == "known_difference"] == []


def test_desa_replay_equals_saved_evaluations(full):
    res, _ = full
    assert res["desa"]["mismatch_count"] == 0
    assert res["desa"]["dev48"]["n"] == 48 and res["desa"]["heldout30"]["n"] == 30


def test_desa_replay_is_deterministic():
    a = desa.run(DEV3, ["django__django-14017"])
    b = desa.run(DEV3, ["django__django-14017"])
    a.pop("_records"), b.pop("_records")
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def test_human_label_override_is_applied():
    d = desa.run(["pydata__xarray-6938"], [])
    assert d["_records"]["dev48"][0]["y"] == 1                 # owner's decision (desa/labels_human.csv)


def test_grader_replay_is_identical_and_offline(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "must-not-be-used")
    r = llm_replay.replay(["django__django-14434", "django__django-12663"])
    assert r == {"instances": 2, "identical": 2, "differs": [], "cache_miss": []}


def test_grader_replay_fails_closed_without_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_replay, "CACHES", (str(tmp_path / "empty"),))
    r = llm_replay.replay(["django__django-14434"])
    assert r["cache_miss"] == ["django__django-14434"] and r["identical"] == 0


def test_artifact_manifest_matches_working_tree():
    r = manifest.verify()
    assert r["ok"], (r["missing"][:5], r["changed"][:5])


def test_artifact_manifest_detects_a_changed_file(tmp_path):
    m = read_json(ROOT / manifest.MANIFEST)
    rel = next(f for f in m["files"] if f.startswith("desa_out/phase2/") and f.endswith("candidate.json"))
    keep = {rel: m["files"][rel], "desa/labels_human.csv": m["files"]["desa/labels_human.csv"]}
    for f in keep:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / f, tmp_path / f)
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({"files": keep}))
    assert manifest.verify(tmp_path, mp)["ok"]
    data = json.loads((tmp_path / rel).read_text())
    first = next(iter(data["inputs"]))
    data["inputs"][first]["runs"][0]["observations"] = {"tampered": True}
    (tmp_path / rel).write_text(json.dumps(data))
    r = manifest.verify(tmp_path, mp)
    assert not r["ok"] and r["changed"] == [rel]
    (tmp_path / "desa/labels_human.csv").unlink()
    assert manifest.verify(tmp_path, mp)["missing"] == ["desa/labels_human.csv"]


def test_gate_inputs_come_from_the_research_outputs():
    """Each gate input file is byte-identical to the research output it was copied from."""
    man = read_json(ROOT / "experiments/inputs/manifest.json")["instances"]
    for iid, roles in man.items():
        for role, e in roles.items():
            src = ROOT / e["source"]
            assert src.exists(), src
            assert sha256_file(src) == e["sha256"], (iid, role)


def test_gate_labels_are_the_report_labels():
    gate = {r["instance_id"]: int(r["y"]) for r in csv.DictReader(open(ROOT / "experiments/inputs/labels.csv"))}
    assert gate == report.text_intent.labels("dev", human=True)
    assert sum(gate.values()) == 23
