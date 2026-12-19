"""Shared helpers for the report replay: labels, metrics, file reading and an input log for provenance."""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Labels as used in the report: Astra labels, with the owner's decision recorded in desa/labels_human.csv
# (pydata__xarray-6938 = drift). Development set: 23 drift / 25 aligned. Held-out set: 14 / 16.
LABELS_DEV = "experiment-6/exp_population/labels_batches_00-10.csv"
LABELS_HELDOUT = "experiment-6/exp_population/labels_batches_11-16.csv"
LABELS_HUMAN = "desa/labels_human.csv"
SAMPLE30 = "desa/analysis/sample30_dev.txt"
EVAL_DEV = "desa_out/eval/20261213-215348"       # saved final DESA evaluation, 48 development instances
EVAL_HELDOUT = "desa_out/eval/20261214-010713"   # saved final DESA evaluation, 30 held-out instances


class InputLog:
    """Every file a replay step reads, with its sha256 (written to the replay receipt)."""

    def __init__(self):
        self.files: dict[str, str] = {}

    def add(self, p: Path) -> Path:
        p = Path(p)
        key = str(p.relative_to(ROOT)) if p.is_absolute() and ROOT in p.parents else str(p)
        if key not in self.files:
            self.files[key] = hashlib.sha256(p.read_bytes()).hexdigest()
        return p


LOG = InputLog()


def path(rel: str | Path) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else ROOT / p


def read_json(rel):
    p = path(rel)
    LOG.add(p)
    return json.loads(p.read_text(encoding="utf-8"))


def read_csv(rel) -> list[dict]:
    p = path(rel)
    LOG.add(p)
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_text(rel) -> str:
    p = path(rel)
    LOG.add(p)
    return p.read_text(encoding="utf-8")


def human_overrides() -> dict[str, int]:
    return {r["instance_id"]: int(r["y"]) for r in read_csv(LABELS_HUMAN)}


def labels(which: str = "dev", human: bool = True) -> dict[str, int]:
    rows = read_csv(LABELS_DEV if which == "dev" else LABELS_HELDOUT)
    y = {r["instance_id"]: int(r["y"]) for r in rows}
    if human:
        y.update({k: v for k, v in human_overrides().items() if k in y})
    return y


def resolved_heldout() -> dict[str, bool]:
    return {r["instance_id"]: r["resolved"] == "resolved" for r in read_csv(LABELS_HELDOUT)}


def batch_ids(batch_dir: str, lo: int, hi: int) -> list[str]:
    ids = []
    for b in range(lo, hi + 1):
        ids += read_text(f"{batch_dir}/batch_{b:02d}.txt").split()
    return ids


def sample30() -> set[str]:
    return set(read_text(SAMPLE30).split())


def latest(rel_dir) -> Path | None:
    d = path(rel_dir)
    f = d / "latest.txt"
    if not f.exists():
        return None
    LOG.add(f)
    return d / f.read_text(encoding="utf-8").strip()


# ---------- metrics (same definitions as the research scripts) ----------

def auroc(scores: list[float], y: list[int]) -> float | None:
    pos = [s for s, t in zip(scores, y) if t == 1]
    neg = [s for s, t in zip(scores, y) if t == 0]
    if not pos or not neg:
        return None
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def confusion(pred: list[bool], y: list[int]) -> dict:
    tp = sum(bool(p) and t == 1 for p, t in zip(pred, y))
    fp = sum(bool(p) and t == 0 for p, t in zip(pred, y))
    fn = sum((not p) and t == 1 for p, t in zip(pred, y))
    tn = sum((not p) and t == 0 for p, t in zip(pred, y))
    rec = tp / (tp + fn) if tp + fn else None
    spec = tn / (tn + fp) if tn + fp else None
    den = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {"TP": tp, "FP": fp, "FN": fn, "TN": tn, "n": tp + fp + fn + tn,
            "recall": rec, "specificity": spec,
            "balanced_acc": (rec + spec) / 2 if rec is not None and spec is not None else None,
            "mcc": (tp * tn - fp * fn) / den if den else None}


def at_threshold(scores: list[float], y: list[int], t: float = 0.5) -> dict:
    return confusion([s >= t for s in scores], y)
