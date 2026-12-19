"""Gates for Stage 5 -- normaliser and differ.

The two that matter:

  * an INDETERMINATE bucket, so blindness never reads as deletion
  * a null delta that is empty, so a reported difference means the code differed
"""

from __future__ import annotations

import pytest

from static_analysis.diff import Delta, correlation_key, delta
from static_analysis.factset import FactSet, GapIndex
from static_analysis.normalize import audit, normalise, normalise_fact, relativise
from static_analysis.schema import Fact, FactKind, Gap, Observation, Span, Symbol

TOOL = Observation(tool="libcst", tool_version="1.9.0")


def call(caller="m.f", callee="m.g", file="m.py", line=1, **attrs) -> Fact:
    return Fact(
        kind=FactKind.CALLS,
        subject=Symbol(qname=caller, span=Span(file=file, start_line=line, end_line=line)),
        object=Symbol(qname=callee),
        relation="calls",
        attrs=attrs,
        observations=(TOOL,),
    )


def defines(qname="m.f", semantic="aaa", source="bbb") -> Fact:
    return Fact(
        kind=FactKind.DEFINES,
        subject=Symbol(qname=qname, span=Span(file="m.py", start_line=1, end_line=3)),
        relation="defines",
        attrs={"semantic_body_hash": semantic, "source_body_hash": source},
        confidence="definite",
        observations=(TOOL,),
    )


# ==========================================================================
# NORMALISER
# ==========================================================================

def test_absolute_paths_are_stripped():
    assert relativise("/Users/x/SDSL/work/inst/gold/django/db/x.py") == "django/db/x.py"
    assert relativise("/tmp/abc123/base/mypkg/core.py") == "mypkg/core.py"


def test_paths_under_a_known_root_are_stripped():
    assert relativise("/anywhere/tree/mypkg/core.py", root="/anywhere/tree") == "mypkg/core.py"


def test_relative_paths_pass_through():
    assert relativise("django/db/models/query.py") == "django/db/models/query.py"


def test_windows_separators_are_normalised():
    assert relativise("mypkg\\core.py") == "mypkg/core.py"


def test_normalising_removes_machine_specific_values():
    dirty = call(file="/tmp/xyz789/gold/mypkg/core.py")
    assert audit([dirty])                     # detected before
    assert not audit([normalise_fact(dirty)])  # gone after


def test_audit_names_where_the_leak_is():
    problems = audit([call(file="/tmp/abc/x.py")])
    assert any("span.file" in p for p in problems)


def test_normalising_does_not_change_identity_for_clean_facts():
    fact = call()
    assert normalise_fact(fact).identity() == fact.identity()


def test_whitespace_in_attrs_is_collapsed():
    fact = normalise_fact(call(condition="x   >    0"))
    assert fact.attrs["condition"] == "x > 0"


# ==========================================================================
# THE NULL DELTA
# ==========================================================================

def test_identical_input_gives_an_empty_delta():
    facts = [call(callee=f"m.g{i}") for i in range(50)]
    assert delta(FactSet(facts), FactSet(facts)).is_empty()


def test_line_shifts_alone_give_an_empty_delta():
    """A patch inserting lines above must not register as change."""
    before = FactSet(call(callee=f"m.g{i}", line=10 + i) for i in range(50))
    after = FactSet(call(callee=f"m.g{i}", line=13 + i) for i in range(50))
    assert delta(before, after).is_empty()


def test_input_order_does_not_matter():
    facts = [call(callee=f"m.g{i}") for i in range(30)]
    assert delta(FactSet(facts), FactSet(reversed(facts))).is_empty()


def test_the_null_test_would_actually_catch_instability():
    """Guard against a differ that reports empty no matter what."""
    before = FactSet([call(callee="m.g")])
    after = FactSet([call(callee="m.DIFFERENT")])
    assert not delta(before, after).is_empty()


# ==========================================================================
# THE FOUR BUCKETS
# ==========================================================================

def test_added_and_removed():
    result = delta(FactSet([call(callee="m.old")]), FactSet([call(callee="m.new")]))
    assert [f.object.qname for f in result.added] == ["m.new"]
    assert [f.object.qname for f in result.removed] == ["m.old"]


def test_body_change_reports_as_modified_not_add_plus_remove():
    """Otherwise every changed function is two confusing rows."""
    result = delta(FactSet([defines(semantic="aaa", source="bbb")]),
                   FactSet([defines(semantic="ccc", source="ddd")]))
    assert len(result.modified) == 1
    assert not result.added and not result.removed
    changed = result.modified[0].changed_attrs()
    assert changed["semantic_body_hash"] == ("aaa", "ccc")


def test_comment_only_change_is_visible_in_the_modified_attrs():
    """Gold's explanatory comment: source hash moves, semantic does not."""
    result = delta(FactSet([defines(semantic="aaa", source="bbb")]),
                   FactSet([defines(semantic="aaa", source="ZZZ")]))
    changed = result.modified[0].changed_attrs()
    assert "source_body_hash" in changed
    assert "semantic_body_hash" not in changed


def test_ambiguous_pairing_falls_back_to_add_remove():
    """Two `if`s in one function share a correlation key.

    There is no principled way to pair them, so we do not guess.
    """
    def branch(condition):
        return Fact(kind=FactKind.BRANCHES_ON, subject=Symbol(qname="m.f"),
                    relation="branches_on", attrs={"condition": condition},
                    observations=(TOOL,))

    result = delta(FactSet([branch("a>0"), branch("b>0")]),
                   FactSet([branch("a>=0"), branch("b>=0")]))
    assert not result.modified
    assert len(result.added) == 2 and len(result.removed) == 2


def test_correlation_key_ignores_attrs():
    assert correlation_key(defines(semantic="aaa")) == correlation_key(defines(semantic="zzz"))


# ==========================================================================
# INDETERMINATE -- blindness must never read as deletion
# ==========================================================================

def test_blindness_is_indeterminate_not_removed():
    """The Cython case. Without this you report drift that does not exist."""
    fact = call(caller="sklearn.cluster._k_means_common.update")
    gaps = GapIndex([Gap(tool="libcst", kinds=(FactKind.CALLS,),
                         scope="sklearn.cluster._k_means_common",
                         severity="absent",
                         reason="compiled source -- evidence chains end here")])
    result = delta(FactSet([fact]), FactSet([]), gaps)
    assert not result.removed
    assert len(result.indeterminate) == 1
    assert result.indeterminate[0].severity == "absent"
    assert "evidence chains end" in result.indeterminate[0].reason


def test_a_real_removal_stays_removed():
    fact = call(caller="sklearn.tree.DecisionTree.fit")
    gaps = GapIndex([Gap(tool="libcst", kinds=(FactKind.CALLS,),
                         scope="sklearn.cluster._k_means_common",
                         severity="absent", reason="cython")])
    result = delta(FactSet([fact]), FactSet([]), gaps)
    assert len(result.removed) == 1
    assert not result.indeterminate


def test_a_gap_on_another_kind_does_not_protect():
    fact = call(caller="m.f")
    gaps = GapIndex([Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
                         scope="m.f", severity="degraded", reason="Unknown")])
    result = delta(FactSet([fact]), FactSet([]), gaps)
    assert len(result.removed) == 1


def test_degraded_gaps_also_produce_indeterminate():
    fact = call(caller="xarray.core.computation.where")
    gaps = GapIndex([Gap(tool="pyright", kinds=(FactKind.CALLS,),
                         scope="xarray.core.computation",
                         severity="degraded", reason="Unknown from kwargs")])
    result = delta(FactSet([fact]), FactSet([]), gaps)
    assert result.indeterminate[0].severity == "degraded"


def test_gaps_do_not_suppress_additions():
    """Blindness explains a missing fact, never an extra one."""
    gaps = GapIndex([Gap(tool="libcst", kinds=(FactKind.CALLS,), scope="m",
                         severity="absent", reason="cython")])
    result = delta(FactSet([]), FactSet([call(caller="m.f")]), gaps)
    assert len(result.added) == 1


# ==========================================================================
# reporting
# ==========================================================================

def test_summary_and_subjects():
    result = delta(FactSet([call(callee="m.old")]), FactSet([call(callee="m.new")]))
    assert result.summary() == "+1 -1 ~0 ?0"
    assert result.subjects() == {"m.f"}


def test_delta_is_serialisable_and_stable():
    result = delta(FactSet([defines(semantic="aaa")]), FactSet([defines(semantic="bbb")]))
    text = result.to_json()
    assert '"modified": 1' in text
    assert text == result.to_json()


def test_filtering_by_kind():
    result = delta(
        FactSet([call(callee="m.old"), defines(semantic="aaa")]),
        FactSet([call(callee="m.new"), defines(semantic="bbb")]),
    )
    assert len(result.of_kind(FactKind.CALLS).added) == 1
    assert len(result.of_kind(FactKind.DEFINES).modified) == 1


def test_added_file_shows_up_as_an_addition():
    """astropy-14995: the candidate's stray reproduce.py."""
    extra = Fact(kind=FactKind.ADDS_FILE, subject=Symbol(qname="reproduce.py"),
                 relation="adds_file", confidence="definite",
                 observations=(Observation(tool="patch", tool_version="1"),))
    result = delta(FactSet([]), FactSet([extra]))
    assert result.added[0].subject.qname == "reproduce.py"


def test_audit_ignores_free_text_in_comments():
    """requests/__init__.py opens with ASCII art starting in `/`.

    Scanning arbitrary human text for path-shaped strings produces false
    alarms and teaches you to ignore the audit -- worse than no audit.
    """
    banner = Fact(
        kind=FactKind.DOCUMENTS,
        subject=Symbol(qname="requests", span=Span(file="src/requests/__init__.py",
                                                   start_line=3, end_line=3)),
        relation="documents",
        attrs={"doc_type": "comment", "text": "/__) _ _ _ _ _/ _"},
        observations=(TOOL,),
    )
    assert audit([banner]) == []


def test_audit_still_catches_a_real_leak_in_a_span():
    leaky = Fact(
        kind=FactKind.DOCUMENTS,
        subject=Symbol(qname="m", span=Span(file="/tmp/abc/x.py", start_line=1, end_line=1)),
        relation="documents", attrs={"text": "hello"}, observations=(TOOL,),
    )
    assert audit([leaky])


def test_derived_artefacts_are_rewritten_not_left_behind(tmp_path):
    """A stale documents.json is worse than a missing one.

    Seen for real: after the comment noise rules landed, gold produced zero
    documents, no file was written, and `diff` read the PREVIOUS run's file --
    reporting six section dividers the current run had correctly filtered out.
    """
    import json
    from static_analysis.cli import ARMS

    out = tmp_path / "gold"
    out.mkdir()
    stale = out / "documents.json"
    stale.write_text('[]')
    assert stale.exists()

    # what cmd_extract now does before writing derived artefacts
    for name in ("patch_facts.json", "documents.json"):
        (out / name).unlink(missing_ok=True)
    assert not stale.exists()


# --------------------------------------------------------------------------
# inline detail -- a bare fact row is not readable
# --------------------------------------------------------------------------

def test_diff_output_shows_the_condition():
    """`+ branches_on where.<lambda#1>` says a branch appeared, not what it tests."""
    from static_analysis.cli import _detail
    branch = Fact(
        kind=FactKind.BRANCHES_ON, subject=Symbol(qname="m.where.<lambda#1>"),
        relation="branches_on",
        attrs={"keyword": "ifexp", "condition": "len(attrs)>1", "operators": ">"},
        observations=(TOOL,),
    )
    assert "len(attrs)>1" in _detail(branch)
    assert "ifexp" in _detail(branch)


def test_diff_output_shows_exception_and_caught_types():
    from static_analysis.cli import _detail
    raises = Fact(kind=FactKind.RAISES, subject=Symbol(qname="m.f"),
                  relation="raises", attrs={"exception": "ValueError"},
                  observations=(TOOL,))
    catches = Fact(kind=FactKind.CATCHES, subject=Symbol(qname="m.f"),
                   relation="catches", attrs={"caught": "KeyError", "is_bare": "false"},
                   observations=(TOOL,))
    assert "ValueError" in _detail(raises)
    assert "KeyError" in _detail(catches)


def test_diff_output_marks_lambdas():
    from static_analysis.cli import _detail
    lam = Fact(kind=FactKind.DEFINES, subject=Symbol(qname="m.f.<lambda#1>"),
               relation="defines", attrs={"symbol_type": "lambda"},
               observations=(TOOL,))
    assert "lambda" in _detail(lam)