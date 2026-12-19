"""Stage 1 orchestration.  Every step runs inside the firewall."""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

from input.profile import load_profile

from .base import base_root, load_base_facts, verify_base
from .firewall import Firewall
from .issues import DEFAULT_ISSUE_CACHE, load_issue, text_sha256
from .retrieval import retrieve
from .schema import STAGE1_SCHEMA_VERSION, Grounding, IssueSpec, Retrieval, RetrievalLimits
from .symbols import SymbolIndex


def scope_dir(project_root: Path, instance_id: str) -> Path:
    return Path(project_root) / "outputs" / "scope" / instance_id


def run_retrieval(instance_id: str, *, project_root: Path = Path("."),
                  issues_path: Path = DEFAULT_ISSUE_CACHE,
                  limits: RetrievalLimits | None = None, with_codeql: bool = False,
                  codeql_binary: str | None = None, relations=None) -> dict:
    project_root = Path(project_root).resolve()
    out = scope_dir(project_root, instance_id)
    with Firewall(project_root, instance_id) as firewall:
        issue = load_issue(instance_id, project_root / issues_path)
        root = base_root(project_root, instance_id)
        if not root.is_dir():
            raise SystemExit(f"no base tree at {root}; prepare the instance first")
        verification = verify_base(issue, root, project_root)
        if verification["status"] == "mismatch":
            raise SystemExit(
                f"base tree is at {verification['head']}, but the issue's base commit "
                f"is {issue.base_commit}; refusing to ground against the wrong code"
            )
        profile = load_profile(issue.repo)
        out.mkdir(parents=True, exist_ok=True)
        facts, facts_source = load_base_facts(project_root, instance_id, root, profile, out)
        index = SymbolIndex.from_facts(facts)
        if relations is None and with_codeql:
            from .codeql import make_provider
            relations = make_provider(base_root=root, facts=facts, profile=profile,
                                      out_dir=out, cache=project_root / "cache",
                                      binary=codeql_binary)
        retrieval = retrieve(issue, index=index, base_root=root, profile=profile,
                             limits=limits, relations=relations)
        _write(out / "retrieval.json", retrieval.model_dump(mode="json"))
    audit = firewall.report()
    _write(out / "firewall_audit.json", {"step": "retrieval", **audit})
    _update_meta(out, "retrieval", {
        "problem_statement_sha256": text_sha256(issue.problem_statement),
        "base_verification": verification,
        "base_facts": facts_source,
        "firewall": {"status": "ok", "project_files_read": len(audit["files_accessed"]),
                     "by_area": _areas(audit["files_accessed"]),
                     "subprocesses": audit["subprocesses"],
                     "audit_file": "firewall_audit.json"},
        "stats": retrieval.stats,
        "issue_seeded_codeql": retrieval.codeql_status,
    })
    return {"retrieval": retrieval, "out": out, "verification": verification,
            "firewall": firewall}


def run_issue_spec(instance_id: str, *, project_root: Path = Path("."),
                   issues_path: Path = DEFAULT_ISSUE_CACHE, settings=None,
                   transport=None, force: bool = False) -> dict:
    """Stage 1.1-1.2: extract (or reuse) the frozen issue-only specification."""
    from .issue_spec import extract_issue_spec, spec_is_current
    from .llm import LLMSettings
    settings = settings or LLMSettings()
    project_root = Path(project_root).resolve()
    out = scope_dir(project_root, instance_id)
    with Firewall(project_root, instance_id) as firewall:
        issue = load_issue(instance_id, project_root / issues_path)
        out.mkdir(parents=True, exist_ok=True)
        path = out / "issue_spec.json"
        existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        if existing and not force and spec_is_current(existing, issue, settings):
            spec, reused = IssueSpec(**existing), True
        else:
            if not Path(settings.cache_dir).is_absolute():
                settings.cache_dir = project_root / settings.cache_dir
            spec, reused = extract_issue_spec(issue, settings, transport=transport), False
            _write(path, spec.model_dump(mode="json"))
    audit = firewall.report()
    _update_meta(out, "issue_spec", {
        "reused_frozen_spec": reused,
        "prompt_version": spec.provenance.prompt_version,
        "model": spec.provenance.model,
        "prompt_sha256": spec.provenance.prompt_sha256,
        "inputs": ["problem_statement"],
        "firewall": {"status": "ok", "project_files_read": len(audit["files_accessed"]),
                     "by_area": _areas(audit["files_accessed"])},
    })
    return {"spec": spec, "out": out, "reused": reused}


def _read_model(path: Path, model, step: str):
    if not path.exists():
        raise SystemExit(f"{path.name} is missing; run the `{step}` step first")
    return model(**json.loads(path.read_text(encoding="utf-8")))


def run_grounding(instance_id: str, *, project_root: Path = Path("."), settings=None,
                  transport=None, force: bool = False) -> dict:
    """Stage 1.5-1.6: map frozen issue items onto retrieved base code."""
    from .grounding import canonical_sha256, ground
    from .llm import LLMSettings
    settings = settings or LLMSettings()
    project_root = Path(project_root).resolve()
    out = scope_dir(project_root, instance_id)
    with Firewall(project_root, instance_id) as firewall:
        spec = _read_model(out / "issue_spec.json", IssueSpec, "issue-spec")
        retrieval = _read_model(out / "retrieval.json", Retrieval, "retrieve-issue")
        path = out / "issue_grounding.json"
        existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        prov = (existing or {}).get("provenance", {})
        from .prompts import GROUNDING_VERSION
        current = (existing is not None and not force
                   and prov.get("prompt_version") == GROUNDING_VERSION
                   and prov.get("issue_spec_sha256") == canonical_sha256(spec.model_dump(mode="json"))
                   and prov.get("retrieval_sha256") == canonical_sha256(retrieval.model_dump(mode="json"))
                   and prov.get("model") == settings.model
                   and prov.get("reasoning_effort") == settings.reasoning_effort)
        if current:
            grounding, reused = Grounding(**existing), True
        else:
            if not Path(settings.cache_dir).is_absolute():
                settings.cache_dir = project_root / settings.cache_dir
            grounding, reused = ground(spec, retrieval, settings, transport=transport), False
            _write(path, grounding.model_dump(mode="json"))
    audit = firewall.report()
    _update_meta(out, "grounding", {
        "reused": reused, "model": grounding.provenance.model,
        "prompt_version": grounding.provenance.prompt_version,
        "prompt_sha256": grounding.provenance.prompt_sha256,
        "inputs": ["issue_spec.json", "retrieval.json"],
        "firewall": {"status": "ok", "project_files_read": len(audit["files_accessed"]),
                     "by_area": _areas(audit["files_accessed"])},
    })
    return {"grounding": grounding, "out": out, "reused": reused}


def run_expected_scope(instance_id: str, *, project_root: Path = Path("."),
                       issues_path: Path = DEFAULT_ISSUE_CACHE) -> dict:
    """Stage 1.7: deterministic compilation of the expected-scope model."""
    from .expected_scope import compile_expected_scope
    project_root = Path(project_root).resolve()
    out = scope_dir(project_root, instance_id)
    with Firewall(project_root, instance_id):
        issue = load_issue(instance_id, project_root / issues_path)
        spec = _read_model(out / "issue_spec.json", IssueSpec, "issue-spec")
        retrieval = _read_model(out / "retrieval.json", Retrieval, "retrieve-issue")
        grounding = _read_model(out / "issue_grounding.json", Grounding, "ground-issue")
        scope = compile_expected_scope(spec, retrieval, grounding, issue.repo, issue.base_commit)
        _write(out / "expected_scope.json", scope.model_dump(mode="json"))
    _update_meta(out, "expected_scope", {"coverage": scope.coverage})
    return {"scope": scope, "out": out}


def _areas(paths: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in paths:
        parts = Path(path).parts
        area = "/".join(parts[:3]) if parts[:1] in (("work",), ("outputs",), ("cache",)) \
            else "/".join(parts[:1])
        counts[area] = counts.get(area, 0) + 1
    return dict(sorted(counts.items()))


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _update_meta(out: Path, step: str, record: dict) -> None:
    path = out / "stage1_meta.json"
    meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    meta["schema_version"] = STAGE1_SCHEMA_VERSION
    meta.setdefault("steps", {})[step] = {
        **record, "finished": _dt.datetime.now().isoformat(timespec="seconds"),
    }
    _write(path, meta)
