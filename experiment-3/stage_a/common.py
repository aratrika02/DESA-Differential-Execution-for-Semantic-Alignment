"""Shared paths and helpers for experiment 3."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]          # experiment-3/
ROOT = EXP.parent                                   # SDSL root
BATCHES = EXP / "exp_population" / "batches"
PROMPTS = EXP / "prompts"
OUT_A = EXP / "outputs" / "stage_a"
LLM_CACHE = ROOT / "cache" / "experiment-3" / "llm"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_config(name: str = "stage_a") -> dict:
    return yaml.safe_load((EXP / "config" / f"{name}.yaml").read_text(encoding="utf-8"))


def batch_ids(batch: str) -> list[str]:
    """batch: '00' or 'batch_00'."""
    name = batch if batch.startswith("batch_") else f"batch_{batch}"
    path = BATCHES / f"{name}.txt"
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def instance_dir(instance_id: str) -> Path:
    path = OUT_A / instance_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))
