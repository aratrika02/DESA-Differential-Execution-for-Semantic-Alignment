"""Failure injection. Each function changes a temporary copy of one instance's inputs (never experiments/inputs).

  missing_file         delete the grades file                                  expected: detected, repaired
  corrupted_file       cut the spec file in half (invalid JSON)                 expected: detected, repaired
  hash_tamper          adversarial: set every grade and harm to 0.0 and the     expected: detected, repaired
                       drift score to 0.0 (valid JSON that would be admitted);
                       not applicable when the file is unchanged (all values already 0.0)
  unrepairable_missing delete the grades file and its store copy               expected: defer
  injected_regression  move one passing PASS_TO_PASS test to "failure" in the   expected: handoff (invariant broken)
                       report and update manifest + store, so the evidence is
                       consistent: simulates a patch that really breaks a test
"""
from __future__ import annotations

import json
from pathlib import Path

from src.common import ROLES, sha256_file

INJECTIONS = ("missing_file", "corrupted_file", "hash_tamper", "unrepairable_missing", "injected_regression")
REPAIRABLE = ("missing_file", "corrupted_file", "hash_tamper")


def apply(name: str, inst_dir: Path, store: Path, expected: dict, instance_id: str) -> dict:
    info = _apply(name, inst_dir, store, expected, instance_id)
    info.setdefault("applicable", True)
    return info


def _apply(name: str, inst_dir: Path, store: Path, expected: dict, instance_id: str) -> dict:
    if name == "missing_file":
        (inst_dir / ROLES["grades"]).unlink()
        return {"name": name, "role": "grades", "expected": "repaired"}
    if name == "corrupted_file":
        p = inst_dir / ROLES["spec"]
        b = p.read_bytes()
        p.write_bytes(b[: len(b) // 2])
        return {"name": name, "role": "spec", "expected": "repaired"}
    if name == "hash_tamper":
        p = inst_dir / ROLES["grades"]
        before = p.read_bytes()
        d = json.loads(before.decode("utf-8"))
        for g in d["grades"]:
            g["p_violated"] = 0.0
        for o in d["other_behaviors"]:
            if o.get("p_unrequested_harm") is not None:
                o["p_unrequested_harm"] = 0.0
        d["scores"]["main"] = 0.0
        p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return {"name": name, "role": "grades", "expected": "repaired", "applicable": p.read_bytes() != before}
    if name == "unrepairable_missing":
        (inst_dir / ROLES["grades"]).unlink()
        (store / expected["grades"]["sha256"]).unlink()
        return {"name": name, "role": "grades", "expected": "defer"}
    if name == "injected_regression":
        p = inst_dir / ROLES["report"]
        d = json.loads(p.read_text(encoding="utf-8"))
        p2p = d[instance_id]["tests_status"]["PASS_TO_PASS"]
        test = p2p["success"].pop(0) if p2p["success"] else "injected::test_regression"
        p2p["failure"].append(test)
        d[instance_id]["resolved"] = False
        p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        h = sha256_file(p)
        (store / h).write_bytes(p.read_bytes())
        expected["report"]["sha256"] = h
        return {"name": name, "role": "report", "test": test, "expected": "handoff"}
    raise ValueError(f"unknown injection {name!r}")
