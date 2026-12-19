"""Gates for Stage 3 -- the data model.

No analysers here.  These tests pin the three rules that everything after
Stage 3 depends on.  Get them wrong and Stage 4 produces facts you have to
regenerate.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from static_analysis.factset import FactSet, GapIndex
from static_analysis.keys import database_key, evidence_key, profile_hash, query_key
from static_analysis.schema import Fact, FactKind, Gap, Observation, Span, Symbol

TOOL = Observation(tool="libcst", tool_version="1.1.0")
OTHER = Observation(tool="codeql", tool_version="2.15.0", query="calls.ql")


def call_fact(caller="a.b.f", callee="a.c.g", span=None, **kw) -> Fact:
    return Fact(
        kind=FactKind.CALLS,
        subject=Symbol(qname=caller, span=span),
        object=Symbol(qname=callee),
        relation="calls",
        observations=(TOOL,),
        **kw,
    )


# ==========================================================================
# RULE 1 -- identity excludes anything that moves
# ==========================================================================

def test_line_numbers_are_not_a_difference():
    """THE rule. A patch shifts every line below it in the file.

    If spans were part of identity, applying a patch would make every fact in
    that file look changed, and the whole comparison would be noise.
    """
    before = call_fact(span=Span(file="a/b.py", start_line=10, end_line=12))
    after = call_fact(span=Span(file="a/b.py", start_line=847, end_line=849))
    assert before.identity() == after.identity()
    assert before.fact_id == after.fact_id


def test_dataflow_path_is_not_a_difference():
    """The same flow through a renamed helper must not read as behaviour change."""
    a = call_fact(path=("x.helper", "x.sink"))
    b = call_fact(path=("x.renamed_helper", "x.sink"))
    assert a.identity() == b.identity()


def test_which_tool_saw_it_is_not_a_difference():
    a = call_fact()
    b = call_fact().model_copy(update={"observations": (OTHER,)})
    assert a.identity() == b.identity()


def test_confidence_is_not_a_difference():
    a = call_fact(confidence="possible")
    b = call_fact(confidence="definite")
    assert a.identity() == b.identity()


def test_real_differences_are_differences():
    base = call_fact()
    assert base.identity() != call_fact(callee="a.c.OTHER").identity()
    assert base.identity() != call_fact(caller="a.b.OTHER").identity()
    assert base.identity() != base.model_copy(update={"attrs": {"kw": "1"}}).identity()
    assert base.identity() != base.model_copy(update={"kind": FactKind.READS}).identity()


def test_fact_id_is_stable_and_prefixed():
    assert call_fact().fact_id == call_fact().fact_id
    assert call_fact().fact_id.startswith("CL-")
    assert Fact(kind=FactKind.DEFINES, subject=Symbol(qname="a.f")).fact_id.startswith("DEF-")


def test_qname_must_not_embed_a_location():
    with pytest.raises(ValidationError):
        Symbol(qname="django/db/models.py:447")


# ==========================================================================
# RULE 2 -- blindness is a Gap, not a low-confidence Fact
# ==========================================================================

def test_confidence_has_no_unavailable_value():
    """'We could not see' must not be expressible as a Fact."""
    with pytest.raises(ValidationError):
        call_fact(confidence="unavailable")


def test_gap_needs_at_least_one_affected_kind():
    with pytest.raises(ValidationError):
        Gap(tool="codeql", kinds=(), scope="x", severity="absent", reason="r")


# ==========================================================================
# RULE 3 -- degraded is not absent
# ==========================================================================

def test_cython_boundary_is_absent_not_degraded():
    """scikit-learn: no evidence CAN exist past a .pyx call."""
    index = GapIndex([
        Gap(tool="codeql", kinds=(FactKind.CALLS,),
            scope="sklearn.cluster._k_means_common",
            severity="absent", reason="call enters Cython extension"),
        Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
            scope="xarray.core.computation.where",
            severity="degraded", reason="Unknown from **kwargs passthrough"),
    ])
    assert index.worst_severity(FactKind.CALLS, "sklearn.cluster._k_means_common") == "absent"
    assert index.worst_severity(FactKind.RETURNS_TYPE, "xarray.core.computation.where") == "degraded"


def test_absent_wins_over_degraded():
    index = GapIndex([
        Gap(tool="a", kinds=(FactKind.CALLS,), scope="m.f", severity="degraded", reason="r"),
        Gap(tool="b", kinds=(FactKind.CALLS,), scope="m.f", severity="absent", reason="r"),
    ])
    assert index.worst_severity(FactKind.CALLS, "m.f") == "absent"


# ==========================================================================
# GapIndex -- the lookup the differ depends on
# ==========================================================================

def test_module_gap_covers_symbols_inside_it():
    index = GapIndex([Gap(tool="libcst", kinds=(FactKind.DEFINES,),
                          scope="sklearn.cluster", severity="absent",
                          reason="parse failed")])
    assert index.is_blind(FactKind.DEFINES, "sklearn.cluster.KMeans.fit")
    assert not index.is_blind(FactKind.DEFINES, "sklearn.tree.Foo")


def test_gap_only_covers_the_kinds_it_names():
    index = GapIndex([Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
                          scope="m.f", severity="degraded", reason="Unknown")])
    assert index.is_blind(FactKind.RETURNS_TYPE, "m.f")
    assert not index.is_blind(FactKind.CALLS, "m.f")


def test_path_scoped_gap_covers_files_under_it():
    index = GapIndex([Gap(tool="libcst", kinds=(FactKind.DEFINES,),
                          scope="sklearn/cluster", severity="absent", reason="cython")])
    assert index.is_blind(FactKind.DEFINES, "sklearn/cluster/_k_means.pyx")


def test_near_patch_marking():
    """Turns '143 unknowns somewhere' into 'unknown at the changed expression'."""
    index = GapIndex([
        Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
            scope="sphinx.ext.autodoc.Documenter.filter_members",
            severity="degraded", reason="Unknown"),
        Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
            scope="sphinx.util.osutil.relpath",
            severity="degraded", reason="Unknown"),
    ])
    marked = index.mark_near_patch(["sphinx.ext.autodoc.Documenter.filter_members"])
    near = {g.scope for g in marked if g.near_patch}
    assert near == {"sphinx.ext.autodoc.Documenter.filter_members"}


# ==========================================================================
# FactSet -- canonical output (Stage 5's null test depends on this)
# ==========================================================================

def test_output_is_independent_of_input_order():
    facts = [call_fact(callee=f"a.c.g{i}") for i in range(20)]
    forward = FactSet(facts).to_json()
    backward = FactSet(list(reversed(facts))).to_json()
    assert forward == backward


def test_duplicates_collapse_and_keep_both_tools():
    """Two analysers agreeing is stronger evidence, not two facts."""
    a = call_fact()
    b = call_fact().model_copy(update={"observations": (OTHER,), "confidence": "definite"})
    merged = FactSet([a, b])
    assert len(merged) == 1
    only = next(iter(merged))
    assert {o.tool for o in only.observations} == {"libcst", "codeql"}
    assert only.confidence == "definite"


def test_spans_survive_serialisation_even_though_identity_ignores_them():
    """Excluded from identity, but still written out as evidence."""
    fact = call_fact(span=Span(file="a/b.py", start_line=10, end_line=12))
    restored = next(iter(FactSet.from_json(FactSet([fact]).to_json())))
    assert restored.subject.span.start_line == 10


def test_round_trip_is_lossless():
    facts = [call_fact(callee=f"m.g{i}", path=("m.h",)) for i in range(5)]
    original = FactSet(facts)
    assert FactSet.from_json(original.to_json()) == original


def test_factset_equality_is_by_identity():
    a = FactSet([call_fact(span=Span(file="x.py", start_line=1, end_line=2))])
    b = FactSet([call_fact(span=Span(file="x.py", start_line=99, end_line=100))])
    assert a == b, "differing only by line number is not a difference"


# ==========================================================================
# Cache keys -- the astropy lesson
# ==========================================================================

BASE_PROFILE = {
    "repo": "astropy/astropy",
    "package_roots": ["astropy"],
    "hash_extensions": [".py", ".pyi", ".pyx", ".c", ".h"],
    "opaque_extensions": [".pyx", ".c", ".h"],
    "skip_dirs": [".git", ".github", "docs"],
    "public_api_policy": {"include_exported_symbols": True},
}


def test_changing_skip_dirs_invalidates_the_cache():
    """astropy__astropy-14995: adding 'examples' moved 1034 files -> 1023.

    Nothing broke, but two runs stopped being comparable. If the cache key
    were tree_hash alone, the second run would reuse results computed under
    the old profile.
    """
    widened = {**BASE_PROFILE, "skip_dirs": [".git", ".github", "docs", "examples"]}
    assert profile_hash(BASE_PROFILE) != profile_hash(widened)
    assert (evidence_key("tree1", BASE_PROFILE, "libcst", "1.1.0")
            != evidence_key("tree1", widened, "libcst", "1.1.0"))


def test_notes_do_not_invalidate_the_cache():
    """Documentation is not a setting."""
    annotated = {**BASE_PROFILE, "notes": "reviewed 2026-09-06"}
    assert profile_hash(BASE_PROFILE) == profile_hash(annotated)


def test_field_order_does_not_matter():
    shuffled = {k: BASE_PROFILE[k] for k in reversed(list(BASE_PROFILE))}
    assert profile_hash(BASE_PROFILE) == profile_hash(shuffled)


def test_editing_a_query_does_not_rebuild_the_database():
    """The two-level split. Django DB builds take minutes; queries take seconds."""
    db = database_key("tree1", BASE_PROFILE, "2.15.0", "py-1.0")
    assert db == database_key("tree1", BASE_PROFILE, "2.15.0", "py-1.0")
    assert query_key(db, "packA", ["s1"]) != query_key(db, "packB", ["s1"])
    assert query_key(db, "packA", ["s1"]) != query_key(db, "packA", ["s2"])


def test_seed_order_does_not_matter():
    db = database_key("t", BASE_PROFILE, "2.15.0", "py-1.0")
    assert query_key(db, "pack", ["a", "b"]) == query_key(db, "pack", ["b", "a"])


def test_tree_and_tool_version_both_matter():
    assert (evidence_key("tree1", BASE_PROFILE, "libcst", "1.1.0")
            != evidence_key("tree2", BASE_PROFILE, "libcst", "1.1.0"))
    assert (evidence_key("tree1", BASE_PROFILE, "libcst", "1.1.0")
            != evidence_key("tree1", BASE_PROFILE, "libcst", "1.2.0"))


# ==========================================================================
# file-level facts -- from the astropy candidate's stray reproduce.py
# ==========================================================================

def test_added_file_is_a_fact_needing_no_analyser():
    """astropy-14995: gold changed 1 file, candidate changed 2 (added reproduce.py)."""
    fact = Fact(kind=FactKind.ADDS_FILE, subject=Symbol(qname="reproduce.py"),
                confidence="definite")
    assert fact.fact_id.startswith("AF-")
    assert json.loads(FactSet([fact]).to_json())[0]["subject"]["qname"] == "reproduce.py"


def test_the_reachability_kind_is_named_honestly():
    """Never 'reachable_from' -- a modelled path is not proof of execution."""
    assert FactKind.STATICALLY_REACHABLE_FROM.value == "statically_reachable_from"
    assert not hasattr(FactKind, "REACHABLE_FROM")
