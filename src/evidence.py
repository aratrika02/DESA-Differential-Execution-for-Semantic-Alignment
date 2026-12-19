"""Evidence check and bounded evidence repair (fail-closed inputs).

For every required file of an instance, in this order:
  missing        the file does not exist
  corrupted      not valid JSON, status not "ok", required fields missing, or a probability outside [0, 1]
  hash_mismatch  sha256 differs from experiments/inputs/manifest.json
Then one chain check: the sha256 of spec / behaviors / rerun must equal the hashes the grades file recorded
when it was made (grades.inputs_sha256), so the grades belong to exactly these inputs.

Repair: at most `max_attempts` rounds; each round restores every bad file from the content-addressed store
(experiments/inputs/store/<expected sha256>) if a copy with that hash exists, then everything is checked again.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from src.common import ROLES, sha256_file

PROB = (int, float)


def _prob(x) -> bool:
    return isinstance(x, PROB) and not isinstance(x, bool) and 0.0 <= x <= 1.0


def shape_errors(role: str, d, instance_id: str) -> list[str]:
    """Structural checks only (no judgement of content)."""
    if not isinstance(d, dict):
        return ["not a JSON object"]
    e: list[str] = []
    if role in ("spec", "behaviors", "grades") and d.get("status") != "ok":
        e.append(f"status is {d.get('status')!r}, not 'ok'")
    if role == "issue":
        if not isinstance(d.get("problem_statement"), str):
            e.append("no problem_statement")
    elif role == "spec":
        for k in ("preconditions", "postconditions", "invariants"):
            items = d.get(k)
            if not isinstance(items, list):
                e.append(f"no {k} list")
                continue
            for it in items:
                if not isinstance(it, dict) or not all(isinstance(it.get(f), str) for f in ("id", "statement", "issue_quote")):
                    e.append(f"{k}: item without id/statement/issue_quote")
    elif role == "behaviors":
        if not isinstance(d.get("behaviors"), list) or not all(isinstance(b, dict) and "id" in b for b in d["behaviors"]):
            e.append("no behaviors list with ids")
    elif role == "rerun":
        if not isinstance(d.get("observation_pairs"), list):
            e.append("no observation_pairs list")
    elif role == "grades":
        if not isinstance(d.get("grades"), list):
            e.append("no grades list")
        else:
            for g in d["grades"]:
                if not isinstance(g, dict) or not isinstance(g.get("item_id"), str) or not _prob(g.get("p_violated")):
                    e.append(f"bad grade {g.get('item_id') if isinstance(g, dict) else g!r}")
        if not isinstance(d.get("other_behaviors"), list):
            e.append("no other_behaviors list")
        else:
            for o in d["other_behaviors"]:
                h = o.get("p_unrequested_harm") if isinstance(o, dict) else "x"
                if h is not None and not _prob(h):
                    e.append(f"bad p_unrequested_harm for {o.get('behavior_id') if isinstance(o, dict) else o!r}")
        if not _prob((d.get("scores") or {}).get("main")):
            e.append("scores.main missing or not in [0, 1]")
        if not isinstance(d.get("inputs_sha256"), dict):
            e.append("no inputs_sha256")
    elif role == "report":
        r = d.get(instance_id)
        if not isinstance(r, dict):
            e.append(f"no entry for {instance_id}")
        else:
            for k in ("patch_successfully_applied", "resolved"):
                if not isinstance(r.get(k), bool):
                    e.append(f"{k} missing")
            ts = r.get("tests_status")
            for k in ("FAIL_TO_PASS", "PASS_TO_PASS"):
                part = (ts or {}).get(k) if isinstance(ts, dict) else None
                if not isinstance(part, dict) or not all(isinstance(part.get(x), list) for x in ("success", "failure")):
                    e.append(f"tests_status.{k} missing")
    return e


def check(inst_dir: Path, instance_id: str, expected: dict) -> tuple[list[dict], dict]:
    """Return (records, data). records: one per role plus the chain check; data: parsed JSON of good files."""
    records, data = [], {}
    for role, fname in ROLES.items():
        p = inst_dir / fname
        exp_sha = expected[role]["sha256"]
        rec = {"role": role, "file": fname, "expected_sha256": exp_sha, "sha256": None, "status": "ok", "detail": []}
        if not p.exists():
            rec["status"], rec["detail"] = "missing", ["file does not exist"]
        else:
            rec["sha256"] = sha256_file(p)
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                errs = shape_errors(role, d, instance_id)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                d, errs = None, [f"invalid JSON: {exc.__class__.__name__}"]
            if errs:
                rec["status"], rec["detail"] = "corrupted", errs
            elif rec["sha256"] != exp_sha:
                rec["status"], rec["detail"] = "hash_mismatch", ["sha256 differs from manifest"]
            else:
                data[role] = d
        records.append(rec)
    chain = {"role": "chain", "file": ROLES["grades"], "status": "ok", "detail": []}
    if all(r["status"] == "ok" for r in records):
        recorded = data["grades"]["inputs_sha256"]
        for role in ("spec", "behaviors", "rerun"):
            actual = next(r["sha256"] for r in records if r["role"] == role)
            if recorded.get(role) != actual:
                chain["detail"].append(f"grades were made from a different {role} file")
        if chain["detail"]:
            chain["status"] = "chain_mismatch"
    else:
        chain["status"], chain["detail"] = "not_checked", ["skipped: a required file is not ok"]
    records.append(chain)
    return records, data


def problems(records: list[dict]) -> list[dict]:
    return [r for r in records if r["status"] not in ("ok", "not_checked")]


def repair_round(inst_dir: Path, records: list[dict], store: Path) -> list[dict]:
    """Restore each bad file from the store copy with the manifest hash. Returns the history entries."""
    hist = []
    for r in problems(records):
        if r["role"] == "chain":
            hist.append({"role": "chain", "problem": r["status"], "action": "none_possible", "ok": False})
            continue
        src = store / r["expected_sha256"]
        if src.exists() and sha256_file(src) == r["expected_sha256"]:
            shutil.copyfile(src, inst_dir / r["file"])
            hist.append({"role": r["role"], "problem": r["status"], "action": "restored_from_store", "ok": True})
        else:
            hist.append({"role": r["role"], "problem": r["status"], "action": "no_valid_copy_in_store", "ok": False})
    return hist


def check_with_repair(inst_dir: Path, instance_id: str, expected: dict, store: Path, max_attempts: int):
    records, data = check(inst_dir, instance_id, expected)
    history: list[dict] = []
    first = [{"role": r["role"], "status": r["status"]} for r in problems(records)]
    attempts = 0
    while problems(records) and attempts < max_attempts:
        attempts += 1
        history.append({"attempt": attempts, "steps": repair_round(inst_dir, records, store)})
        records, data = check(inst_dir, instance_id, expected)
    repair = {"attempts": attempts, "max_attempts": max_attempts, "problems_found": first,
              "history": history, "resolved": bool(first) and not problems(records)}
    return records, data, repair
