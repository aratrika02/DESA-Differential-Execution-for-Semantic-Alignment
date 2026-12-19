"""Stage 0: trustworthy patch footprint and seed manifests.

The implementation contains no SWE-bench instance names or repository symbol
names.  Git supplies the complete file footprint, LibCST supplies structural
edit sites, and CodeQL facts supply affected (never edited) symbols -- but only
when those facts were produced from exactly this arm's own seed manifest.

Four categories are kept apart:

- what the patch directly edited (``edit_sites``, ``edited_symbols``);
- unchanged code the edit may influence (``affected_symbols``: callers and
  upstream functions only);
- unchanged code the edited code uses (``downstream_dependencies``: callees,
  guarded calls, argument flow) -- context, never counted as affected;
- what could not be determined (``coverage.gaps``).
"""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from input.models import Profile
from input.profile import is_skipped
from static_analysis.changes import (
    DefinitionChange,
    compare_definitions,
    decorated_start,
    seed_facts,
    seed_span,
)
from static_analysis.factset import FactSet
from static_analysis.schema import Fact, FactKind

SCHEMA_VERSION = "2"
NON_BEHAVIOURAL = {"documentation_only", "formatting_only"}
DOCUMENTATION_STATEMENTS = {"comment", "docstring"}
PYTHON_SUFFIXES = {".py", ".pyi", ".pyx"}
NON_PRODUCTION_SCRIPT_ROLES = {"reproduction_scenario", "auxiliary_script", "test"}


# --------------------------------------------------------------------------
# entry points
# --------------------------------------------------------------------------

def build_instance(
    instance_id: str,
    manifest: dict[str, Any],
    static_dir: Path,
    profile: Profile,
) -> dict[str, Path]:
    """Build gold and candidate Stage 0 manifests from existing evidence."""
    static_dir = Path(static_dir)
    base_facts = FactSet.read(static_dir / "base" / "libcst_facts.json")
    base_gaps = _read_gaps(static_dir / "base" / "libcst_gaps.json")
    outputs: dict[str, Path] = {}
    for arm in ("gold", "candidate"):
        arm_facts = FactSet.read(static_dir / arm / "libcst_facts.json")
        payload = build_arm(
            instance_id=instance_id,
            arm=arm,
            base_root=Path(manifest["arms"]["base"]["path"]),
            arm_root=Path(manifest["arms"][arm]["path"]),
            base_facts=base_facts,
            arm_facts=arm_facts,
            profile=profile,
            static_dir=static_dir,
            base_gaps=base_gaps,
            arm_gaps=_read_gaps(static_dir / arm / "libcst_gaps.json"),
        )
        destination = static_dir / arm / "stage0_scope.json"
        destination.write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
        )
        outputs[arm] = destination
    return outputs


def build_arm(
    *,
    instance_id: str,
    arm: str,
    base_root: Path,
    arm_root: Path,
    base_facts: Iterable[Fact],
    arm_facts: Iterable[Fact],
    profile: Profile,
    static_dir: Path | None = None,
    base_gaps: Iterable[Any] | None = None,
    arm_gaps: Iterable[Any] | None = None,
) -> dict[str, Any]:
    base_facts = list(base_facts)
    arm_facts = list(arm_facts)
    base_defs = [fact for fact in base_facts if fact.kind is FactKind.DEFINES]
    arm_defs = [fact for fact in arm_facts if fact.kind is FactKind.DEFINES]

    changes = compare_definitions(base_facts, arm_facts)
    all_files = git_file_changes(base_root, arm_root, profile)
    files = [item for item in all_files if item["role"] != "environment_noise"]
    ignored = [item["path"] for item in all_files if item["role"] == "environment_noise"]
    _attach_libcst_status(
        files, base_facts, arm_facts,
        None if base_gaps is None else [_gap_dict(g) for g in base_gaps],
        None if arm_gaps is None else [_gap_dict(g) for g in arm_gaps],
    )

    texts = {
        item["path"]: (
            _read(Path(base_root) / (item["old_path"] or item["path"])),
            _read(Path(arm_root) / item["path"]),
        )
        for item in files
    }
    definition_sites = [_edit_site(change) for change in changes]
    file_sites, line_stats = _file_scope_sites(files, definition_sites, texts)
    edit_sites = definition_sites + file_sites

    edited = [_symbol_record(c) for c in changes if c.change not in NON_BEHAVIOURAL]
    documentation = [_symbol_record(c) for c in changes if c.change == "documentation_only"]
    formatting = [_symbol_record(c) for c in changes if c.change == "formatting_only"]

    base_seeds = [_seed_record(fact, change, base_defs)
                  for change in changes for fact in seed_facts([change], "base")]
    arm_seeds = [_seed_record(fact, change, arm_defs)
                 for change in changes for fact in seed_facts([change], "arm")]

    codeql = _codeql_evidence(static_dir, arm, base_seeds, arm_seeds)
    affected, dependencies = (
        _relations(
            codeql["facts"], changes,
            qname_files=_qname_files(base_defs + arm_defs),
            definition_spans={"base": _definition_spans(base_defs),
                              "arm": _definition_spans(arm_defs)},
            subclasses=_subclass_names(base_defs + arm_defs),
            profile=profile,
            roots={"base": Path(base_root), "arm": Path(arm_root)},
        ) if codeql["status"] == "available" else ([], [])
    )
    _attach_codeql_status(files, codeql, base_seeds, arm_seeds)

    artifacts = []
    for item in files:
        if item["role"] == "production_source":
            continue
        artifact = dict(item)
        if item["role"] in NON_PRODUCTION_SCRIPT_ROLES and item["change"] != "deleted":
            artifact["verification_status"] = "not_executed"
            artifact["evidence_role"] = (
                "author_claim_not_observed_behavior"
                if item["role"] == "reproduction_scenario"
                else "author_provided_script_not_executed"
            )
        artifacts.append(artifact)

    gaps = _coverage_gaps(files, changes, file_sites, codeql, base_seeds, arm_seeds,
                          affected)
    return {
        "schema_version": SCHEMA_VERSION,
        "instance_id": instance_id,
        "arm": arm,
        "file_changes": files,
        "edit_sites": edit_sites,
        "edited_symbols": edited,
        "documentation_only_symbols": documentation,
        "formatting_only_symbols": formatting,
        "affected_symbols": affected,
        "downstream_dependencies": dependencies,
        "changed_artifacts": artifacts,
        "seed_manifest": {"base": base_seeds, "arm": arm_seeds},
        "coverage": {
            "changed_files_total": len(files),
            "changed_files_structurally_analysed": sum(
                1 for item in files if item["structurally_analysed"]
            ),
            "direct_edit_sites": len(edit_sites),
            "definition_edit_sites": len(definition_sites),
            "file_scope_edit_sites": len(file_sites),
            "direct_symbol_identities": len({item["stable_id"] for item in edited}),
            "affected_symbols": len(affected),
            "affected_by_role": dict(Counter(item["role"] for item in affected)),
            "affected_by_call_form": dict(Counter(
                item.get("call_form") or item.get("reached_through", "unknown")
                for item in affected)),
            "downstream_dependencies": len(dependencies),
            "downstream_by_role": dict(Counter(item["role"] for item in dependencies)),
            "codeql_status": codeql["status"],
            "codeql_reason": codeql["reason"],
            "changed_lines": line_stats,
            "ignored_untracked_files": ignored,
            "gaps": gaps,
        },
    }


# --------------------------------------------------------------------------
# Git footprint
# --------------------------------------------------------------------------

def _git(args: list[str], cwd: Path) -> bytes:
    # Stage 0 only reads.  GIT_OPTIONAL_LOCKS=0 stops `git diff` from taking
    # index.lock to refresh the stat cache, so a read never blocks a user's git.
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, check=True, env=env
    ).stdout


def git_file_changes(base_root: Path, arm_root: Path, profile: Profile) -> list[dict]:
    """Complete Git footprint, including skipped and non-Python files."""
    raw = _git(["diff", "--name-status", "-z", "--find-renames", "HEAD"], arm_root)
    tokens = [t for t in raw.decode("utf-8", errors="surrogateescape").split("\0") if t]
    changes: list[tuple[str, str, str | None]] = []
    index = 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if status.startswith(("R", "C")):
            old_path, path = tokens[index], tokens[index + 1]
            index += 2
            changes.append(("renamed" if status.startswith("R") else "copied", path, old_path))
        else:
            path = tokens[index]
            index += 1
            changes.append(({
                "A": "added", "D": "deleted", "M": "modified", "T": "type_changed",
                "U": "unmerged",
            }.get(status[0], "modified"), path, None))

    untracked = _git(["ls-files", "--others", "--exclude-standard", "-z"], arm_root)
    known = {path for _, path, _ in changes}
    untracked_set = {
        path for path in untracked.decode("utf-8", errors="surrogateescape").split("\0")
        if path and path not in known
    }
    changes.extend(("added", path, None) for path in sorted(untracked_set))

    records = []
    for status, path, old_path in sorted(changes, key=lambda row: row[1]):
        role, role_confidence = classify_file(path, profile)
        if path in untracked_set and is_environment_noise(path):
            # Only untracked files can be noise: a tracked file the patch
            # edits is patch content whatever its name.
            role, role_confidence = "environment_noise", "definite"
        in_profile, reason = _analysis_status(path, status, profile)
        before_text = "" if status == "added" else _read(Path(base_root) / (old_path or path))
        after_text = "" if status == "deleted" else _read(Path(arm_root) / path)
        records.append({
            "path": path,
            "old_path": old_path,
            "change": status,
            "role": role,
            "role_confidence": role_confidence,
            "in_analysis_profile": in_profile,
            "structurally_analysed": in_profile,   # refined by _attach_libcst_status
            "analysis_reason": reason,
            "hunks": _hunks(before_text, after_text),
        })
    return records


_NOISE_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}
_NOISE_SUFFIXES = {".pyc", ".pyo"}
_NOISE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ipynb_checkpoints"}


def is_environment_noise(path: str) -> bool:
    """OS and interpreter by-products that no patch author wrote."""
    value = Path(path)
    return (value.name.lower() in _NOISE_NAMES
            or value.suffix.lower() in _NOISE_SUFFIXES
            or any(part in _NOISE_DIRS for part in value.parts))


_REPRO = re.compile(r"(^|[_\-.])(repro|reproduce|reproduction|reproducer)(?=$|[_\-.\d])")
_CONFIG_NAMES = {
    "pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pytest.ini",
    "makefile", "dockerfile", "manifest.in", "noxfile.py", ".coveragerc",
    ".pre-commit-config.yaml", ".gitignore", ".gitattributes", ".editorconfig",
}
_CONFIG_SUFFIXES = {".toml", ".ini", ".cfg", ".yaml", ".yml"}
_DOC_STEMS = {"readme", "changes", "changelog", "authors", "news", "history",
              "license", "contributing", "install"}


def classify_file(path: str, profile: Profile | None = None) -> tuple[str, str]:
    """Repository-independent file-role classification.

    Package code is recognised first, using the profile's package roots: a
    ``django/test/`` or ``sphinx/testing/`` module inside the package is
    production code even though its directory name says "test".  Python files
    outside the package roots are scripts the patch author added (tests,
    reproductions, or auxiliary scripts), never production source.
    """
    value = Path(path)
    dirs = [part.lower() for part in value.parts[:-1]]
    name = value.name.lower()
    stem = value.stem.lower()
    suffix = value.suffix.lower()
    is_test_name = (name.startswith("test_") or stem.endswith("_test")
                    or name == "conftest.py")

    if suffix in PYTHON_SUFFIXES:
        if profile is not None and _in_package_roots(path, profile):
            if "tests" in dirs or is_test_name:
                return "test", "definite"
            return "production_source", "definite"
        if is_test_name or any(
            d in {"test", "tests", "testing"} or d.startswith("test_") for d in dirs
        ):
            return "test", "definite"
        if _REPRO.search(stem):
            return "reproduction_scenario", "possible"
        if name in _CONFIG_NAMES:
            return "configuration_or_build", "possible"
        if profile is None:
            return "production_source", "possible"
        return "auxiliary_script", "possible"

    if name in _CONFIG_NAMES or suffix in _CONFIG_SUFFIXES \
            or (suffix == ".txt" and (stem.startswith(("requirements", "constraints"))
                                      or "requirements" in dirs)):
        return "configuration_or_build", "possible"
    if "docs" in dirs or "doc" in dirs or suffix in {".md", ".rst", ".txt"} \
            or stem in _DOC_STEMS:
        return "documentation", "definite" if suffix in {".md", ".rst"} else "possible"
    return "other", "possible"


def _in_package_roots(path: str, profile: Profile) -> bool:
    return any(path == root or path.startswith(root.rstrip("/") + "/")
               for root in profile.package_roots)


def _analysis_status(path: str, status: str, profile: Profile) -> tuple[bool, str]:
    if not path.endswith(".py"):
        return False, "LibCST analysis currently supports Python .py files only"
    if is_skipped(path, profile.skip_dirs):
        return False, "path is excluded by the repository analysis profile"
    if not _in_package_roots(path, profile):
        return False, "path is outside the configured Python package roots"
    if status == "deleted":
        return True, "analysed on the base side before deletion"
    return True, "analysed by LibCST"


def _hunks(before: str, after: str) -> list[dict]:
    """Changed line ranges per side; ``None`` where a side has no lines."""
    a, b = before.splitlines(), after.splitlines()
    result = []
    for tag, a0, a1, b0, b1 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        result.append({
            "before": [a0 + 1, a1] if a1 > a0 else None,
            "after": [b0 + 1, b1] if b1 > b0 else None,
        })
    return result


# --------------------------------------------------------------------------
# per-file analysis status
# --------------------------------------------------------------------------

def _attach_libcst_status(files, base_facts, arm_facts, base_gaps, arm_gaps) -> None:
    """Record whether LibCST actually produced evidence, not just whether it should."""
    facts_by_side = {"base": _files_with_facts(base_facts), "arm": _files_with_facts(arm_facts)}
    gaps_by_side = {"base": base_gaps, "arm": arm_gaps}
    for item in files:
        if not item["in_analysis_profile"]:
            item["libcst_status"] = "not_analysed"
            continue
        sides = {"added": ("arm",), "deleted": ("base",)}.get(item["change"], ("base", "arm"))
        failures = []
        seen = False
        for side in sides:
            path = (item["old_path"] or item["path"]) if side == "base" else item["path"]
            seen = seen or path in facts_by_side[side]
            for gap in gaps_by_side[side] or ():
                if gap.get("scope") == path and gap.get("severity") == "absent":
                    failures.append(f"{side}: {gap.get('reason', '')}")
        if failures:
            item["libcst_status"] = "parse_failed"
            item["structurally_analysed"] = False
            item["analysis_reason"] = "; ".join(failures)[:300]
        elif seen:
            item["libcst_status"] = "analysed"
        elif all(gaps_by_side[side] is not None for side in sides):
            item["libcst_status"] = "analysed_no_facts"
        else:
            item["libcst_status"] = "analysed_no_facts_unverified"


def _files_with_facts(facts: Iterable[Fact]) -> set[str]:
    return {fact.subject.span.file for fact in facts if fact.subject.span is not None}


def _attach_codeql_status(files, codeql, base_seeds, arm_seeds) -> None:
    seeded = {seed["span"]["file"] for seed in base_seeds + arm_seeds if seed["span"]}
    degraded = {gap.get("scope") for gap in codeql["gaps"]
                if gap.get("severity") == "degraded"}
    for item in files:
        paths = {item["path"], item["old_path"]} - {None}
        if not item["structurally_analysed"]:
            item["codeql_status"] = "not_applicable"
        elif codeql["status"] != "available":
            item["codeql_status"] = codeql["status"]
        else:
            item["codeql_status"] = "seeded" if paths & seeded else "not_seeded"
        item["codeql_degraded"] = bool(paths & degraded)


# --------------------------------------------------------------------------
# edit sites
# --------------------------------------------------------------------------

def _edit_site(change: DefinitionChange) -> dict[str, Any]:
    return {
        "kind": "definition",
        "stable_id": change.key.stable_id,
        "qname": change.qname,
        "definition_kind": change.key.kind,
        "definition_role": change.key.role,
        "occurrence": change.key.occurrence,
        "change": change.change,
        "facets": list(change.facets),
        "before_span": _site_span(change.before),
        "after_span": _site_span(change.after),
    }


def _site_span(fact: Fact | None) -> dict[str, Any] | None:
    """Definition span widened to its decorators (LibCST starts at ``def``)."""
    if fact is None or fact.subject.span is None:
        return None
    span = fact.subject.span
    return {
        "file": span.file,
        "start_line": decorated_start(fact) or span.start_line,
        "end_line": span.end_line,
    }


def _file_scope_sites(files, definition_sites, texts) -> tuple[list[dict], dict]:
    """Map EVERY changed line, one line at a time.

    Mapping whole ranges let a module-level line ride along with an adjacent
    changed definition: one overlapping line marked the entire range as mapped.
    Each non-blank changed line is now either inside a changed definition's
    span (decorators included) or recorded here as a file-scope site.
    """
    sites: list[dict] = []
    stats = Counter(changed_lines=0, blank_lines=0, in_definition_sites=0,
                    in_file_scope_sites=0, unmapped=0)
    for item in files:
        path, old_path = item["path"], item["old_path"] or item["path"]
        before_text, after_text = texts[item["path"]]
        side_info = {
            "before": (old_path, before_text.splitlines(),
                       _statement_index(before_text) if item["structurally_analysed"] else None),
            "after": (path, after_text.splitlines(),
                      _statement_index(after_text) if item["structurally_analysed"] else None),
        }
        if not item["hunks"]:
            sites.append(_file_site(item, "meta", None, None, [], [], set(),
                                    "file_metadata", "no line content changed (empty file, "
                                    "rename, mode change or binary)"))
            continue
        for index, hunk in enumerate(item["hunks"]):
            uncovered: dict[str, list[int]] = {"before": [], "after": []}
            kinds: set[str] = set()
            blank_only = True
            for side in ("before", "after"):
                line_range = hunk[side]
                if not line_range:
                    continue
                file_path, lines, statements = side_info[side]
                for line in range(line_range[0], line_range[1] + 1):
                    stats["changed_lines"] += 1
                    text = lines[line - 1] if line - 1 < len(lines) else ""
                    if not text.strip():
                        stats["blank_lines"] += 1
                        continue
                    blank_only = False
                    if _covered(line, file_path, side, definition_sites):
                        stats["in_definition_sites"] += 1
                        continue
                    uncovered[side].append(line)
                    stats["in_file_scope_sites"] += 1
                    if item["structurally_analysed"]:
                        kinds.add(_statement_kind(statements, line, text))
            if not uncovered["before"] and not uncovered["after"]:
                if blank_only:
                    sites.append(_file_site(item, index, hunk["before"], hunk["after"],
                                            [], [], set(), "whitespace",
                                            "only blank lines changed"))
                continue
            if item["structurally_analysed"]:
                nature = "documentation" if kinds <= DOCUMENTATION_STATEMENTS else "code"
                reason = ("changed lines outside every changed definition "
                          "(module-level or class-independent statements)")
            else:
                nature = "non_python" if not item["path"].endswith(".py") else "unanalysed_python"
                reason = item["analysis_reason"]
            sites.append(_file_site(
                item, index,
                _bounds(uncovered["before"]), _bounds(uncovered["after"]),
                uncovered["before"], uncovered["after"], kinds, nature, reason,
            ))
    return sites, dict(stats)


def _file_site(item, index, before_range, after_range, before_lines, after_lines,
               kinds, nature, reason) -> dict:
    path, old_path = item["path"], item["old_path"] or item["path"]
    facets = (["module_level"] if item["structurally_analysed"] and nature in {"code", "documentation"}
              else [nature] if nature in {"whitespace", "file_metadata"} else ["file_content"])
    return {
        "kind": "file_scope",
        "stable_id": f"file|{path}|hunk{index}",
        "qname": None,
        "definition_kind": None,
        "definition_role": None,
        "occurrence": None,
        "change": item["change"],
        "facets": facets,
        "edit_nature": nature,
        "statement_kinds": sorted(kinds),
        "before_span": ({"file": old_path, "start_line": before_range[0],
                         "end_line": before_range[1]} if before_range else None),
        "after_span": ({"file": path, "start_line": after_range[0],
                        "end_line": after_range[1]} if after_range else None),
        "before_lines": before_lines,
        "after_lines": after_lines,
        "reason": reason,
    }


def _bounds(lines: list[int]) -> list[int] | None:
    return [min(lines), max(lines)] if lines else None


def _covered(line: int, path: str, side: str, sites: list[dict]) -> bool:
    for site in sites:
        span = site.get(f"{side}_span")
        if span and span["file"] == path and span["start_line"] <= line <= span["end_line"]:
            return True
    return False


def _statement_index(text: str) -> list[tuple[int, int, str]] | None:
    """Top-level statements as (first line incl. decorators, last line, kind)."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    index = []
    for node in tree.body:
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        index.append((start, node.end_lineno or node.lineno, _kind_of(node)))
    return index


def _kind_of(node: ast.stmt) -> str:
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return "import"
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        return "assignment"
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
            and isinstance(node.value.value, str):
        return "docstring"
    if isinstance(node, ast.Expr):
        return "expression"
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return "inside_unchanged_definition"
    if isinstance(node, ast.Delete):
        return "delete"
    if isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While,
                         ast.AsyncWith, ast.AsyncFor)) or type(node).__name__ in {"Match", "TryStar"}:
        return "block"
    return type(node).__name__.lower()


def _statement_kind(index, line: int, text: str) -> str:
    if text.strip().startswith("#"):
        return "comment"
    if index is None:
        return "unparsed"
    for start, end, kind in index:
        if start <= line <= end:
            return kind
    return "other"


# --------------------------------------------------------------------------
# symbols and seeds
# --------------------------------------------------------------------------

def _symbol_record(change: DefinitionChange) -> dict[str, Any]:
    span = _site_span(change.after or change.before)
    return {
        "stable_id": change.key.stable_id,
        "qname": change.qname,
        "module": change.key.module,
        "container": change.key.container,
        "definition_kind": change.key.kind,
        "definition_role": change.key.role,
        "occurrence": change.key.occurrence,
        "change": change.change,
        "facets": list(change.facets),
        "file": span["file"] if span else None,
    }


def _seed_record(fact: Fact, change: DefinitionChange, definitions: list[Fact]) -> dict[str, Any]:
    """The exact span CodeQL receives -- shared with `static_analysis.cli relate`."""
    span = seed_span(fact, definitions)
    return {
        "stable_id": change.key.stable_id,
        "qname": change.qname,
        "seed_kind": _seed_kind(change),
        "facets": list(change.facets),
        "span": ({"file": span[0], "start_line": span[1], "end_line": span[2]}
                 if span else None),
    }


def _seed_kind(change: DefinitionChange) -> str:
    if change.key.kind == "class":
        return "class"
    if change.key.role.startswith("property_"):
        return "property_accessor"
    return "callable"


# --------------------------------------------------------------------------
# CodeQL evidence: only this arm's own, current seeds
# --------------------------------------------------------------------------

def _codeql_evidence(static_dir, arm, base_seeds, arm_seeds) -> dict[str, Any]:
    empty = {"facts": {}, "gaps": []}
    if static_dir is None:
        return {**empty, "status": "not_run", "reason": "no CodeQL output directory supplied"}
    folder = Path(static_dir) / arm
    sides = {"base": "base_", "arm": ""}
    metas = {side: _read_json(folder / f"{prefix}codeql_meta.json")
             for side, prefix in sides.items()}
    if metas["arm"] is None and metas["base"] is None:
        return {**empty, "status": "not_run",
                "reason": "CodeQL has not been run for this arm"}
    if any(meta is None or meta.get("pair") != arm for meta in metas.values()):
        return {**empty, "status": "stale_layout",
                "reason": "CodeQL output predates independent per-arm seeding (it was "
                          "seeded with the union of both patches); its facts are not "
                          "used. Re-run `python -m static_analysis.cli relate`."}
    expected = {"base": base_seeds, "arm": arm_seeds}
    for side, meta in metas.items():
        wanted = sorted({(s["span"]["file"], s["span"]["start_line"], s["span"]["end_line"])
                         for s in expected[side] if s["span"]})
        recorded = sorted(tuple(item) for item in meta.get("seed_spans", []))
        if wanted != recorded:
            return {**empty, "status": "stale_seeds",
                    "reason": f"CodeQL {side}-side seeds {recorded} differ from the current "
                              f"Stage 0 seeds {wanted}; the evidence changed after `relate` "
                              "ran, so its facts are not used. Re-run relate."}
    facts, gaps, blanket = {}, [], []
    for side, prefix in sides.items():
        path = folder / f"{prefix}codeql_facts.json"
        facts[side] = list(FactSet.read(path)) if path.exists() else []
        for gap in _read_gaps(folder / f"{prefix}codeql_gaps.json") or []:
            gap = _gap_dict(gap)
            gaps.append(gap)
            if gap.get("scope") == "." and gap.get("severity") == "absent" and expected[side]:
                blanket.append(f"{side}: {gap.get('reason', '')}")
    if blanket:
        return {"facts": {}, "gaps": gaps, "status": "unavailable",
                "reason": "; ".join(blanket)[:400]}
    return {"facts": facts, "gaps": gaps, "status": "available",
            "reason": "CodeQL run with this arm's own base and patched seed manifests"}


def _relations(facts_by_side, changes, *, qname_files=None, definition_spans=None,
               subclasses=None, profile=None, roots=None) -> tuple[list[dict], list[dict]]:
    """Split CodeQL relations by direction.

    affected (influenced by the edit):  callers, and functions the edit is
                                        statically reachable from.
    downstream (used by the edit):      callees, calls guarded by the edit's
                                        conditions, argument flow targets.
    Edges between two edited symbols, and nested functions inside an edited
    function (part of the edit itself), are neither.

    Every record also says WHERE the other symbol lives (``file``, ``role``:
    production code vs tests) and, for callers, HOW the call reaches the edit
    (``call_form``): ``named`` when the call site names the edited function,
    ``indirect`` when it goes through a variable or parameter holding a
    function (a callback), ``implicit`` for protocol methods such as
    ``__call__``.  Upstream records carry ``reached_through``: if every caller
    of the edited symbol is indirect, everything above it was reached only by
    CodeQL's guess about which function a variable holds -- a much weaker link.
    """
    qname_files = qname_files or {}
    definition_spans = definition_spans or {}
    subclasses = subclasses or {}
    roots = roots or {}
    line_cache: dict[tuple[str, str], list[str]] = {}
    edited = [c for c in changes if c.change not in NON_BEHAVIOURAL]
    by_qname: dict[str, list[DefinitionChange]] = {}
    for change in edited:
        by_qname.setdefault(change.qname, []).append(change)
    direct = set(by_qname)
    edited_functions = {c.qname for c in edited if c.key.kind != "class"}

    buckets: dict[str, dict[tuple[str, str], dict]] = {"affected": {}, "downstream": {}}
    caller_forms: dict[str, set[str]] = {}
    for side, facts in facts_by_side.items():
        for fact in facts:
            placement = _direction(fact, direct)
            if placement is None:
                continue
            bucket, relation, edited_end, other = placement
            if other is None or edited_end.qname not in direct:
                continue
            if other.qname in direct or _looks_like_non_symbol(other.qname) \
                    or any(other.qname.startswith(q + ".") for q in edited_functions):
                continue
            ids, how = _resolve_edited(edited_end, by_qname[edited_end.qname], side)
            file = (other.span.file if other.span is not None
                    else qname_files.get(other.qname))
            record = buckets[bucket].setdefault((other.qname, relation), {
                "qname": other.qname,
                "relation": relation,
                "codeql_kind": fact.kind.value,
                "connected_to": edited_end.qname,
                "connected_to_stable_ids": set(),
                "identity_resolution": set(),
                "sides": set(),
                "file": file,
                "role": (classify_file(file, profile)[0] if file else "unknown"),
                "confidence": fact.confidence,
                "provenance": "codeql",
            })
            record["connected_to_stable_ids"].update(ids)
            record["identity_resolution"].add(how)
            record["sides"].add(side)
            if "distance" in fact.attrs:
                distance = int(fact.attrs["distance"])
                record["min_distance"] = min(record.get("min_distance", distance), distance)
            if relation == "caller":
                # CodeQL anchors the caller at its `def` line, not at the call
                # site, so read the caller's whole body.
                form = _call_form(
                    edited_end.qname, fact.attrs.get("calltype", ""),
                    _body(roots.get(side), definition_spans.get(side, {}).get(other.qname, []),
                          line_cache),
                    subclasses,
                )
                record.setdefault("call_forms", set()).add(form)
                caller_forms.setdefault(edited_end.qname, set()).add(form)

    for record in buckets["affected"].values():
        if record["relation"] == "caller":
            forms = record.pop("call_forms", set())
            record["call_form"] = (forms.pop() if len(forms) == 1
                                   else "mixed" if forms else "unknown")
        elif record["relation"] == "upstream_reachable":
            forms = caller_forms.get(record["connected_to"], set())
            record["reached_through"] = (
                "unknown" if not forms
                else "indirect_calls_only" if forms <= {"indirect"}
                else "named_calls" if "indirect" not in forms
                else "mixed"
            )
    return tuple(  # type: ignore[return-value]
        [_finalise(buckets[name][key]) for key in sorted(buckets[name])]
        for name in ("affected", "downstream")
    )


def _qname_files(definitions: Iterable[Fact]) -> dict[str, str]:
    return {fact.subject.qname: fact.subject.span.file
            for fact in definitions if fact.subject.span is not None}


def _definition_spans(definitions: Iterable[Fact]) -> dict[str, list[tuple[str, int, int]]]:
    spans: dict[str, list[tuple[str, int, int]]] = {}
    for fact in definitions:
        span = fact.subject.span
        if span is not None:
            spans.setdefault(fact.subject.qname, []).append(
                (span.file, span.start_line, span.end_line))
    return spans


def _body(root: Path | None, spans: list[tuple[str, int, int]], cache: dict) -> str:
    """Source of a definition (all same-named definitions), or '' if unknown."""
    if root is None or not spans:
        return ""
    chunks = []
    for file, start, end in spans:
        key = (str(root), file)
        if key not in cache:
            cache[key] = _read(root / file).splitlines()
        chunks.extend(cache[key][start - 1:end])
    return "\n".join(chunks)


def _subclass_names(definitions: Iterable[Fact]) -> dict[str, set[str]]:
    """Class short name -> short names of every class that inherits from it.

    Uses the `bases` LibCST records for each class.  Short names are enough
    here: the result only decides whether a caller's code names a class that
    inherits an edited constructor.
    """
    children: dict[str, set[str]] = {}
    for fact in definitions:
        if (fact.attrs.get("definition_kind") or fact.attrs.get("symbol_type")) != "class":
            continue
        name = fact.subject.qname.rsplit(".", 1)[-1]
        for base in filter(None, fact.attrs.get("bases", "").split(",")):
            base_name = re.sub(r"\[.*$", "", base.strip()).rsplit(".", 1)[-1]
            children.setdefault(base_name, set()).add(name)
    descendants: dict[str, set[str]] = {}
    for root in children:
        seen, stack = set(), list(children[root])
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(children.get(current, ()))
        descendants[root] = seen
    return descendants


def _call_form(edited_qname: str, calltype: str, line: str,
               subclasses: dict[str, set[str]] | None = None) -> str:
    """Does the caller's code name the edited function, or reach it indirectly?

    ``line`` is the caller's source.  A caller that both names the function
    and calls a variable is reported ``named``: the named call is real.
    """
    parts = edited_qname.split(".")
    name = parts[-1]
    owner = parts[-2] if len(parts) > 1 else ""
    if not line:
        return "unknown"
    if name.startswith("<lambda"):
        return "indirect"           # a lambda has no name to call it by
    if name in {"__init__", "__new__"} or calltype == "CallTypeClass":
        # Constructor: `Owner(...)` or `super().__init__(...)` names it; a
        # variable holding the class (`documenter(...)`) does not.
        # Calling a subclass that inherits this constructor also names it
        # (`DeleteQuery(model)` runs `Query.__init__`).
        for cls in {owner, *(subclasses or {}).get(owner, ())}:
            if re.search(rf"\b{re.escape(cls)}\s*\(", line):
                return "named"
        if f".{name}(" in line:
            return "named"
        return "indirect"
    if name.startswith("__") and name.endswith("__"):
        return "implicit"           # __call__, __iter__, ... via protocol syntax
    if re.search(rf"\b{re.escape(name)}\s*\(", line):
        return "named"
    return "indirect"


def _direction(fact: Fact, direct: set[str]):
    if fact.kind is FactKind.CALLS:
        direction = fact.attrs.get("calldirection")
        if direction is None:      # older facts: infer from which end is edited
            subject_in = fact.subject.qname in direct
            object_in = fact.object is not None and fact.object.qname in direct
            direction = ("internal" if subject_in and object_in else
                         "outbound" if subject_in else "inbound" if object_in else None)
        if direction == "inbound":
            return "affected", "caller", fact.object, fact.subject
        if direction == "outbound":
            return "downstream", "callee", fact.subject, fact.object
        return None
    if fact.kind is FactKind.STATICALLY_REACHABLE_FROM:
        return "affected", "upstream_reachable", fact.subject, fact.object
    if fact.kind is FactKind.CONTROLS:
        return "downstream", "guarded_call", fact.subject, fact.object
    if fact.kind is FactKind.MAY_FLOW_TO:
        return "downstream", "argument_flows_to", fact.subject, fact.object
    return None


def _resolve_edited(endpoint, candidates: list[DefinitionChange], side: str):
    """Map a CodeQL endpoint (a qname) back to stable definition identities."""
    if len(candidates) == 1:
        return [candidates[0].key.stable_id], "unique_qname"
    span = endpoint.span
    if span is not None:
        hits = []
        for change in candidates:
            fact = change.before if side == "base" else change.after
            if fact is None or fact.subject.span is None:
                continue
            start = decorated_start(fact) or fact.subject.span.start_line
            if fact.subject.span.file == span.file and \
                    start <= span.start_line <= fact.subject.span.end_line:
                hits.append(change.key.stable_id)
        if hits:
            return hits, "span"
    return [c.key.stable_id for c in candidates], "ambiguous_qname"


def _finalise(record: dict) -> dict:
    for key in ("connected_to_stable_ids", "identity_resolution", "sides"):
        record[key] = sorted(record[key])
    return record


def _looks_like_non_symbol(value: str) -> bool:
    return "/" in value or value.endswith((".py", ".rst", ".md", ".toml"))


# --------------------------------------------------------------------------
# coverage gaps
# --------------------------------------------------------------------------

def _coverage_gaps(files, changes, file_sites, codeql, base_seeds, arm_seeds,
                   affected=()) -> list[dict]:
    gaps = []
    for item in files:
        if item.get("libcst_status") == "parse_failed":
            gaps.append({"kind": "libcst_parse_failed", "path": item["path"],
                         "reason": item["analysis_reason"]})
        elif not item["structurally_analysed"]:
            gaps.append({"kind": "changed_file_not_structurally_analysed",
                         "path": item["path"], "reason": item["analysis_reason"]})
        if item.get("codeql_degraded"):
            gaps.append({"kind": "codeql_endpoints_unresolved", "path": item["path"],
                         "reason": "some CodeQL endpoints in this file matched no LibCST "
                                   "symbol and were dropped"})
    for site in file_sites:
        if site["edit_nature"] == "code":
            gaps.append({
                "kind": "module_level_edit_not_seeded",
                "path": (site["after_span"] or site["before_span"])["file"],
                "site": site["stable_id"],
                "statement_kinds": site["statement_kinds"],
                "reason": "CodeQL seeds are definition spans; this module-level edit is "
                          "recorded as an edit site but has no impact analysis yet",
            })
    for change in changes:
        if "unparseable_body" in change.facets:
            gaps.append({"kind": "unparseable_body", "stable_id": change.key.stable_id,
                         "reason": "the body could not be parsed for a structural hash; "
                                   "treated as modified because its source text changed"})
    if codeql["status"] == "available":
        traced = Counter(item["connected_to"] for item in affected)
        for change in changes:
            if change.change in NON_BEHAVIOURAL:
                continue
            accessor = change.key.role.startswith("property_")
            class_state = change.key.kind == "class" and "class_body" in change.facets
            if not (accessor or class_state):
                continue
            gaps.append({
                "kind": "attribute_users_not_traced",
                "stable_id": change.key.stable_id,
                "edit": change.key.role if accessor else "class_body",
                "affected_found_by_calls": traced.get(change.qname, 0),
                "reason": ("code uses a property or class attribute by reading or "
                           "assigning it (obj.x, obj.x = v), which the call graph does "
                           "not record; affected symbols for this edit are a lower "
                           "bound, and 0 means 'not traced', not 'none'"),
            })
    if (base_seeds or arm_seeds) and codeql["status"] != "available":
        gaps.append({"kind": f"codeql_{codeql['status']}", "reason": codeql["reason"]})
    return gaps


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _gap_dict(gap: Any) -> dict:
    return gap.model_dump(mode="json") if hasattr(gap, "model_dump") else dict(gap)


def _read_gaps(path: Path) -> list[dict] | None:
    data = _read_json(path)
    return None if data is None else list(data)


def _read_json(path: Path):
    path = Path(path)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _read(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")
