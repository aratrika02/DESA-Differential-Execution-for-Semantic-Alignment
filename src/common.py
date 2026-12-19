"""Shared helpers for the SDSL progress-gate system: paths, hashing, JSON, config, text matching."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = "sdsl-gate-receipt/0.1"

# role -> file name inside experiments/inputs/<instance_id>/
ROLES = {
    "issue": "issue.json",
    "spec": "issue_spec.json",
    "behaviors": "patch_behaviors.json",
    "rerun": "reproduction_rerun.json",
    "grades": "grades_deepseek.json",
    "report": "report.json",
}

ACTIONS = ("admit", "defer", "handoff")
TIERS = ("high", "medium", "low")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_config(path: str | Path) -> dict:
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    cfg["_path"] = str(path.relative_to(ROOT))
    cfg["_sha256"] = sha256_file(path)
    return cfg


def resolve(p: str | Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def rel(p: str | Path) -> str:
    """Path relative to the repository root when it is inside it, else absolute."""
    p = resolve(p)
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def read_labels(inputs_dir: Path) -> dict[str, int]:
    with open(inputs_dir / "labels.csv", encoding="utf-8") as f:
        return {r["instance_id"]: int(r["y"]) for r in csv.DictReader(f)}


def norm_text(s: str) -> str:
    """Unicode NFKC, drop zero-width characters, collapse all whitespace."""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"[​‌‍﻿]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def quote_in_text(quote: str, text: str, mode: str) -> bool:
    if mode == "exact":
        return quote in text
    if mode == "normalized":
        return norm_text(quote) in norm_text(text)
    raise ValueError(f"unknown quote_match mode {mode!r}")
