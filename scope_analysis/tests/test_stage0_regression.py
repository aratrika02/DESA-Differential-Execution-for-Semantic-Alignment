"""Regression cases from real SWE-bench Verified instances.

These exercise the extraction holes Stage 0 was built to close.  They read the
prepared arms under ``work/`` and skip when an instance is not prepared, so the
suite still runs on a fresh checkout.  Only LibCST runs (over the changed
files), so no CodeQL or Git access is needed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from input.profile import load_profile
from static_analysis.changes import compare_definitions, seed_facts, seed_spans
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.factset import FactSet

REPO = Path(__file__).resolve().parents[2]

# instance -> (changed files, {arm: expected (qname, role, change, facets)})
CASES = {
    "django__django-14349": (["django/core/validators.py"], {
        "gold": {
            ("django.core.validators.URLValidator", "class", "modified", ("class_body",)),
            ("django.core.validators.URLValidator.__call__", "method", "modified", ("body",)),
        },
        "candidate": {
            ("django.core.validators.URLValidator.__call__", "method", "modified",
             ("body", "documentation")),
        },
    }),
    "django__django-16032": ([
        "django/db/models/fields/related_lookups.py",
        "django/db/models/sql/query.py",
        "django/db/models/lookups.py",
    ], {
        "gold": {
            ("django.db.models.fields.related_lookups.RelatedIn.get_prep_lookup",
             "method", "modified", ("body",)),
            ("django.db.models.sql.query.Query", "class", "modified", ("class_body",)),
            ("django.db.models.sql.query.Query.has_select_fields",
             "property_getter", "removed", ("definition",)),
            ("django.db.models.sql.query.Query.set_values", "method", "modified", ("body",)),
        },
        "candidate": {
            ("django.db.models.lookups.In.get_prep_lookup", "method", "modified",
             ("body", "documentation")),
        },
    }),
    "sphinx-doc__sphinx-8035": (["sphinx/ext/autodoc/__init__.py"], {
        "gold": {
            ("sphinx.ext.autodoc.ClassDocumenter", "class", "modified", ("class_body",)),
            ("sphinx.ext.autodoc.ModuleDocumenter", "class", "modified", ("class_body",)),
            ("sphinx.ext.autodoc.merge_members_option", "function", "added", ("definition",)),
        },
        "candidate": {
            ("sphinx.ext.autodoc.ClassDocumenter", "class", "modified", ("class_body",)),
            ("sphinx.ext.autodoc.ModuleDocumenter", "class", "modified", ("class_body",)),
            ("sphinx.ext.autodoc.Documenter.filter_members", "method", "modified", ("body",)),
        },
    }),
    "django__django-13406": (["django/db/models/query.py", "django/db/models/sql/query.py"], {
        "gold": {
            ("django.db.models.query.QuerySet.query", "property_setter", "modified", ("body",)),
        },
        "candidate": {
            ("django.db.models.query.QuerySet.query", "property_setter", "modified",
             ("body", "documentation")),
            ("django.db.models.sql.query.Query.set_values", "method", "modified", ("body",)),
        },
    }),
    "django__django-14434": (["django/db/backends/base/schema.py"], {
        "gold": {
            ("django.db.backends.base.schema.BaseDatabaseSchemaEditor._create_unique_sql",
             "method", "modified", ("body",)),
        },
        "candidate": {
            ("django.db.backends.base.schema.BaseDatabaseSchemaEditor._index_columns",
             "method", "modified", ("body", "documentation")),
        },
    }),
}


def _arm_root(instance: str, manifest: dict, arm: str) -> Path:
    recorded = Path(manifest["arms"][arm]["path"])
    return recorded if recorded.is_dir() else REPO / "work" / instance / arm


def _changes(instance: str, arm: str, files: list[str]):
    manifest_path = REPO / "work" / instance / "input_manifest.json"
    if not manifest_path.exists():
        pytest.skip(f"{instance} is not prepared under work/")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_root = _arm_root(instance, manifest, "base")
    arm_root = _arm_root(instance, manifest, arm)
    if not base_root.is_dir() or not arm_root.is_dir():
        pytest.skip(f"{instance} arms are not available")
    profile = load_profile(manifest["repo"])
    base = FactSet(LibCSTExtractor().run(base_root, profile, only_files=files).facts)
    current = FactSet(LibCSTExtractor().run(arm_root, profile, only_files=files).facts)
    return base, current, compare_definitions(base, current)


@pytest.mark.parametrize("instance, arm", [
    (instance, arm) for instance in CASES for arm in ("gold", "candidate")
])
def test_real_instance_edit_sites(instance, arm):
    files, expected = CASES[instance]
    _, _, changes = _changes(instance, arm, files)
    found = {(c.qname, c.key.role, c.change, c.facets) for c in changes}
    assert expected[arm] <= found, sorted(found)
    # A method-only edit never drags its class in as a direct edit.
    if arm == "candidate" and instance == "django__django-14349":
        assert not any(c.key.kind == "class" for c in changes)


def test_removed_property_getter_seeds_base_side_only():
    _, _, changes = _changes("django__django-16032", "gold", CASES["django__django-16032"][0])
    [removed] = [c for c in changes if c.change == "removed"]
    assert seed_facts([removed], "base") and not seed_facts([removed], "arm")


def test_setter_only_seed_excludes_getter():
    base, current, changes = _changes("django__django-13406", "gold",
                                      CASES["django__django-13406"][0])
    [setter] = [c for c in changes if c.key.role == "property_setter"]
    [(path, lo, hi)] = seed_spans(seed_facts([setter], "arm"), current)
    getter = next(f for f in current.of_kind(setter.after.kind)
                  if f.subject.qname == setter.qname
                  and f.attrs.get("definition_role") == "property_getter")
    assert path == getter.subject.span.file
    assert lo > getter.subject.span.end_line
