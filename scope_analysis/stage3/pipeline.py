"""Stage 3 orchestration: summarise each patch alone, then judge the pair."""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

from .firewall import ARMS, STAGE1_FILES, JudgeFirewall, SummaryFirewall
from .rules import rule_verdict
from .summary import issue_scope, patch_scope

SUMMARY_SCHEMA_VERSION = "1"


def _scope(project_root: Path, instance_id: str) -> Path:
    return Path(project_root) / "outputs" / "scope" / instance_id


def _read(path: Path, hint: str) -> dict:
    if not path.exists():
        raise SystemExit(f"{path.name} is missing for {path.parent.name}; run {hint} first")
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, payload: dict) -> str:
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return text


def run_summary(instance_id: str, arm: str, *, project_root: Path = Path(".")) -> dict:
    if arm not in ARMS:
        raise SystemExit(f"arm must be one of {', '.join(ARMS)}")
    project_root = Path(project_root).resolve()
    scope = _scope(project_root, instance_id)
    with SummaryFirewall(project_root, instance_id, arm=arm) as firewall:
        stage1 = {name: _read(scope / name, "Stage 1 (python -m scope_analysis.cli stage1)")
                  for name in STAGE1_FILES}
        profile = _read(scope / arm / "scope_profile.json",
                        "Stage 2 (python -m scope_analysis.cli stage2)")
        issue = issue_scope(stage1["expected_scope.json"], stage1["issue_spec.json"],
                            stage1["retrieval.json"])
        payload = {"schema_version": SUMMARY_SCHEMA_VERSION, "instance_id": instance_id,
                   "issue": issue, "patch": patch_scope(issue, profile)}
        _write(scope / arm / "scope_summary.json", payload)
    return {"summary": payload, "firewall": firewall.report()}


def run_alignment(instance_id: str, *, project_root: Path = Path("."), mode: str = "llm",
                  settings=None, transport=None) -> dict:
    project_root = Path(project_root).resolve()
    scope = _scope(project_root, instance_id)
    with JudgeFirewall(project_root, instance_id) as firewall:
        summaries = {arm: _read(scope / arm / "scope_summary.json", "the summary step")
                     for arm in ARMS}
        issue = summaries["gold"]["issue"]
        if summaries["candidate"]["issue"] != issue:
            raise SystemExit("the two summaries disagree about the issue scope; re-run both")
        patches = {arm: summaries[arm]["patch"] for arm in ARMS}
        rule = rule_verdict(issue, patches["gold"], patches["candidate"])
        judged = None
        if mode == "llm":
            from ..stage1.llm import LLMSettings
            from .judge import judge
            settings = settings or LLMSettings()
            if not Path(settings.cache_dir).is_absolute():
                settings.cache_dir = project_root / settings.cache_dir
            judged = judge(issue, patches, settings, transport=transport)
        final = judged["verdict"] if judged else rule["verdict"]
        payload = {
            "instance_id": instance_id,
            "verdict": final,
            "verdict_source": "judge" if judged else "rule",
            "margin": (judged or rule).get("margin"),
            "reason": (judged or rule)["reason"],
            "judge": judged,
            "rule": rule,
            "judge_agrees_with_rule": (judged["verdict"] == rule["verdict"]) if judged else None,
        }
        _write(scope / "scope_alignment.json", payload)
    meta_path = scope / "stage3_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta.update({"mode": mode, "verdict": final, "finished":
                 _dt.datetime.now().isoformat(timespec="seconds"),
                 "model": judged["model"] if judged else None,
                 "firewall": {"status": "ok", "files_read": len(firewall.report()["files_accessed"])}})
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"alignment": payload, "issue": issue, "patches": patches,
            "firewall": firewall.report()}
