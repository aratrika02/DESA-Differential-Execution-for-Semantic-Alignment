"""Shared paths and helpers for Stage B (re-uses stage_a/common.py)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stage_a"))

from common import (EXP, LLM_CACHE, PROMPTS, ROOT, batch_ids, load_config,  # noqa: E402,F401
                    read_json, write_json)
from common import instance_dir as stage_a_dir  # noqa: E402,F401

OUT_B = EXP / "outputs" / "stage_b"


def b_dir(instance_id: str) -> Path:
    path = OUT_B / instance_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_prompt_file(name: str) -> tuple[str, str, str]:
    import re
    text = (PROMPTS / name).read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def out_file(d: Path, name: str, save_as: str | None) -> Path:
    """Main output file, or dev_versions/<stem>_<save_as>.json for side-by-side dev runs."""
    if not save_as:
        return d / name
    (d / "dev_versions").mkdir(exist_ok=True)
    return d / "dev_versions" / f"{Path(name).stem}_{save_as}.json"
