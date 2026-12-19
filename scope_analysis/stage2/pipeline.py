"""Stage 2 orchestration: profile each patch inside its own firewall."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path

from input.profile import load_profile
from static_analysis.factset import FactSet

from .firewall import ARMS, PatchFirewall
from .profile import PROFILE_SCHEMA_VERSION, profile_patch


def repo_of(instance_id: str) -> str:
    """`django__django-13406` -> `django/django` (SWE-bench naming)."""
    return instance_id.rsplit("-", 1)[0].replace("__", "/", 1)


def profile_dir(project_root: Path, instance_id: str, arm: str) -> Path:
    return Path(project_root) / "outputs" / "scope" / instance_id / arm


def run_patch_profile(instance_id: str, arm: str, *, project_root: Path = Path(".")) -> dict:
    if arm not in ARMS:
        raise SystemExit(f"--arm must be one of {', '.join(ARMS)}")
    project_root = Path(project_root).resolve()
    static = project_root / "outputs" / "static" / instance_id
    out = profile_dir(project_root, instance_id, arm)
    with PatchFirewall(project_root, instance_id, arm=arm) as firewall:
        stage0_path = static / arm / "stage0_scope.json"
        if not stage0_path.exists():
            raise SystemExit(f"{stage0_path.relative_to(project_root)} is missing; run Stage 0 "
                             f"(python -m scope_analysis.cli stage0 {instance_id}) first")
        stage0 = json.loads(stage0_path.read_text(encoding="utf-8"))
        base_root = project_root / "work" / instance_id / "base"
        patched_root = project_root / "work" / instance_id / arm
        for root in (base_root, patched_root):
            if not root.is_dir():
                raise SystemExit(f"no tree at {root.relative_to(project_root)}; prepare the "
                                 "instance first")
        documents_path = static / arm / "documents.json"
        documents = json.loads(documents_path.read_text(encoding="utf-8")) \
            if documents_path.exists() else []
        payload = profile_patch(
            instance_id=instance_id, stage0=stage0, base_root=base_root,
            patched_root=patched_root,
            base_facts=list(FactSet.read(static / "base" / "libcst_facts.json")),
            patched_facts=list(FactSet.read(static / arm / "libcst_facts.json")),
            profile=load_profile(repo_of(instance_id)),
            documents=documents,
        )
        out.mkdir(parents=True, exist_ok=True)
        text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        (out / "scope_profile.json").write_text(text, encoding="utf-8")
        audit = firewall.report()
        (out / "firewall_audit.json").write_text(
            json.dumps({"step": "patch_profile", **audit}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    _update_meta(project_root, instance_id, arm, {
        "profile_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "schema_version": PROFILE_SCHEMA_VERSION,
        "inputs": ["work/<id>/base", f"work/<id>/{arm}", "outputs/static/<id>/base/libcst_facts.json",
                   f"outputs/static/<id>/{arm}/(stage0_scope, libcst_facts, documents).json"],
        "firewall": {"status": "ok", "project_files_read": len(audit["files_accessed"]),
                     "subprocesses": audit["subprocesses"]},
        "summary_counts": payload["summary_counts"],
    })
    return {"profile": payload, "out": out, "firewall": audit}


def _update_meta(project_root: Path, instance_id: str, arm: str, record: dict) -> None:
    path = Path(project_root) / "outputs" / "scope" / instance_id / "stage2_meta.json"
    meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    meta["schema_version"] = PROFILE_SCHEMA_VERSION
    meta.setdefault("arms", {})[arm] = {
        **record, "finished": _dt.datetime.now().isoformat(timespec="seconds")}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
