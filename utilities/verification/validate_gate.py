"""SDSL gate check of the detailed gate receipt (experiments/gate_receipt.json); the course schema is checked by utilities.verification.validate.

    python -m utilities.verification.validate_gate --strict experiments/gate_receipt.json

Always checks the structure: required keys and types, allowed values (action, risk tier, verdict, evidence
status), sha256 format, and that each action is consistent with what the receipt records:
  admit   -> all evidence ok, both checkers complete, no failed high-risk claim, invariant holds,
             drift score below its threshold
  defer   -> some evidence not ok, or a checker incomplete / not run
  handoff -> both checkers complete and at least one reason given
--strict also recomputes the sha256 of experiments/inputs/manifest.json and of every input file it lists, and
checks that each baseline receipt's expected hashes equal the manifest. Exit code 0 = valid, 1 = invalid.
"""
from __future__ import annotations

import argparse
import re
import sys

from src.common import ACTIONS, ROLES, SCHEMA_VERSION, TIERS, read_json, resolve, sha256_file

HEX = re.compile(r"^[0-9a-f]{64}$")
EVIDENCE_STATUS = {"ok", "missing", "corrupted", "hash_mismatch", "chain_mismatch", "not_checked"}
VERDICTS = {"pass", "fail", "not_graded"}
RECEIPT_KEYS = ["run", "schema_version", "instance_id", "action", "reasons", "config", "evidence", "repair",
                "checker1", "checker2", "claims", "unwarranted_claims"]


def check_receipt(r: dict, n: int, err: list[str]) -> None:
    where = f"receipts[{n}] {r.get('instance_id')}"
    for k in RECEIPT_KEYS:
        if k not in r:
            err.append(f"{where}: missing key {k}")
    if err and any(e.startswith(where + ": missing") for e in err):
        return
    if r["schema_version"] != SCHEMA_VERSION:
        err.append(f"{where}: schema_version {r['schema_version']!r}")
    if r["action"] not in ACTIONS:
        err.append(f"{where}: action {r['action']!r} not in {ACTIONS}")
    if not isinstance(r["reasons"], list) or not r["reasons"]:
        err.append(f"{where}: reasons must be a non-empty list")
    if r["run"].get("kind") not in ("baseline", "injection"):
        err.append(f"{where}: run.kind {r['run'].get('kind')!r}")
    roles = [e.get("role") for e in r["evidence"]]
    if sorted(roles) != sorted(list(ROLES) + ["chain"]):
        err.append(f"{where}: evidence roles {roles}")
    for e in r["evidence"]:
        if e.get("status") not in EVIDENCE_STATUS:
            err.append(f"{where}: evidence {e.get('role')} status {e.get('status')!r}")
        for k in ("expected_sha256", "sha256"):
            v = e.get(k)
            if v is not None and not HEX.match(v):
                err.append(f"{where}: evidence {e.get('role')} {k} is not a sha256")
    for c in r["claims"]:
        if c.get("risk_tier") not in TIERS:
            err.append(f"{where}: claim {c.get('claim_id')} tier {c.get('risk_tier')!r}")
        if c.get("check", {}).get("verdict") not in VERDICTS:
            err.append(f"{where}: claim {c.get('claim_id')} verdict {c.get('check', {}).get('verdict')!r}")
        if not HEX.match(c.get("provenance", {}).get("source_sha256") or ""):
            err.append(f"{where}: claim {c.get('claim_id')} has no source sha256")

    ev_ok = all(e["status"] in ("ok",) for e in r["evidence"])
    c1, c2 = r["checker1"].get("status"), r["checker2"].get("status")
    if r["action"] == "admit":
        if not ev_ok:
            err.append(f"{where}: admit with evidence not ok")
        if c1 != "complete" or c2 != "complete":
            err.append(f"{where}: admit without both checkers complete")
        elif r["checker1"]["failed_claims"]["high"]:
            err.append(f"{where}: admit with failed high-risk claims")
        elif not r["checker2"]["invariant"]["holds"]:
            err.append(f"{where}: admit with the invariant broken")
        elif r["checker1"]["drift_score"] >= r["config"]["thresholds"]["drift_score"]:
            err.append(f"{where}: admit with drift score {r['checker1']['drift_score']}")
    elif r["action"] == "defer":
        if ev_ok and c1 == "complete" and c2 == "complete":
            err.append(f"{where}: defer although evidence is ok and both checkers are complete")
    elif r["action"] == "handoff":
        if c1 != "complete" or c2 != "complete":
            err.append(f"{where}: handoff without both checkers complete (should be defer)")


def strict_checks(doc: dict, err: list[str]) -> None:
    mp = resolve(doc["inputs_manifest"]["path"])
    if sha256_file(mp) != doc["inputs_manifest"]["sha256"]:
        err.append("inputs manifest sha256 differs from the receipt")
    manifest = read_json(mp)["instances"]
    inputs = mp.parent
    for iid, roles in manifest.items():
        for role, e in roles.items():
            p = inputs / iid / e["file"]
            if not p.exists() or sha256_file(p) != e["sha256"]:
                err.append(f"input {iid}/{e['file']} missing or changed")
            s = inputs / "store" / e["sha256"]
            if not s.exists() or sha256_file(s) != e["sha256"]:
                err.append(f"store copy of {iid}/{e['file']} missing or changed")
    for n, r in enumerate(doc["receipts"]):
        if r.get("run", {}).get("kind") != "baseline":
            continue
        exp = manifest.get(r["instance_id"])
        if exp is None:
            err.append(f"receipts[{n}]: {r['instance_id']} not in the manifest")
            continue
        for e in r["evidence"]:
            if e["role"] in exp and e.get("expected_sha256") != exp[e["role"]]["sha256"]:
                err.append(f"receipts[{n}] {r['instance_id']}: {e['role']} hash differs from the manifest")
    cfg = resolve(doc["config"]["path"])
    if not cfg.exists() or sha256_file(cfg) != doc["config"]["sha256"]:
        err.append(f"config {doc['config']['path']} missing or changed since the run")


def validate(path, strict: bool) -> list[str]:
    err: list[str] = []
    try:
        doc = read_json(resolve(path))
    except Exception as exc:  # noqa: BLE001
        return [f"cannot read {path}: {exc}"]
    for k in ("schema_version", "mode", "config", "inputs_manifest", "summary", "unwarranted_claims", "receipts"):
        if k not in doc:
            err.append(f"missing top-level key {k}")
    if err:
        return err
    if doc["schema_version"] != SCHEMA_VERSION:
        err.append(f"schema_version {doc['schema_version']!r}")
    if not doc["receipts"]:
        err.append("no receipts")
    if not doc["unwarranted_claims"]:
        err.append("no unwarranted claims listed")
    for n, r in enumerate(doc["receipts"]):
        check_receipt(r, n, err)
    base = [r for r in doc["receipts"] if r.get("run", {}).get("kind") == "baseline"]
    if doc["summary"].get("instances") != len(base):
        err.append("summary.instances does not match the baseline receipts")
    if strict and not err:
        strict_checks(doc, err)
    return err


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("receipt")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    err = validate(a.receipt, a.strict)
    if err:
        print(f"INVALID: {len(err)} problem(s)")
        for e in err[:50]:
            print("  -", e)
        sys.exit(1)
    doc = read_json(resolve(a.receipt))
    print(f"VALID{' (strict)' if a.strict else ''}: {len(doc['receipts'])} receipts, {doc['summary']}")


if __name__ == "__main__":
    main()
