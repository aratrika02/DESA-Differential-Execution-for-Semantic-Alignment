"""Stage 6 tests -- the CodeQL bridge, without CodeQL.

Everything here runs in milliseconds and needs no database, because the parts
worth pinning are not the queries. They are the joins and the failure modes:

    does (file, line) resolve to the RIGHT symbol, innermost first
    does an unresolvable endpoint become a Gap rather than vanish
    does a missing CLI produce gaps rather than an empty fact set
    does a broken call graph get refused instead of reported as "no calls"
    do line numbers stay out of fact identity

The queries themselves are exercised by
`scripts/selftest_codeql_null.py`, which needs a real database.
"""

from __future__ import annotations

import json
import shutil

import pytest

from static_analysis.extractors.codeql import (
    ANCHOR_COLUMNS,
    QUERY_KINDS,
    CodeQLExtractor,
    SpanIndex,
    _decode,
    looks_like_test,
)
from static_analysis.extractors.codeql import QUERY_DIR as PACK_QUERIES
from static_analysis.cli import _caller_counts_text, _changed_symbols
from static_analysis.factset import FactSet
from static_analysis.schema import Fact, FactKind, Observation, Span, Symbol


@pytest.fixture(autouse=True)
def no_ambient_codeql(monkeypatch):
    """Pretend CodeQL is not installed, for every test in this file.

    Two reasons, both learned the hard way.

    CORRECTNESS. `find_codeql(None)` falls back to `shutil.which`, so these
    tests read the developer's PATH. `test_missing_cli_...` passed on a machine
    without the CLI and failed on one with it -- the test was measuring the
    environment, not the code.

    SPEED. Constructing an extractor calls `codeql version`, which spawns a
    subprocess. With the CLI installed that turned a 0.2 s file into a 5 s one,
    once per constructed extractor.

    A unit test for the bridge must not care whether CodeQL exists. The tests
    that genuinely need it are in `scripts/selftest_codeql_null.py`.
    """
    monkeypatch.setattr(shutil, "which", lambda name, *args, **kwargs: None)


def defines(
    qname: str,
    path: str,
    start: int,
    end: int,
    *,
    symbol_type: str = "",
    semantic_body_hash: str = "",
    decorators: str = "",
) -> Fact:
    attrs = {}
    if symbol_type:
        attrs["symbol_type"] = symbol_type
    if semantic_body_hash:
        attrs["semantic_body_hash"] = semantic_body_hash
    if decorators:
        attrs["decorators"] = decorators
    return Fact(
        kind=FactKind.DEFINES,
        subject=Symbol(qname=qname, span=Span(file=path, start_line=start, end_line=end)),
        relation="defines",
        attrs=attrs,
        confidence="definite",
        observations=(Observation(tool="libcst", tool_version="test"),),
    )


@pytest.fixture
def index() -> SpanIndex:
    """A module with a class, a method, and a lambda inside the method."""
    return SpanIndex.from_facts(
        [
            defines("pkg.m.C", "pkg/m.py", 10, 40),
            defines("pkg.m.C.f", "pkg/m.py", 15, 30),
            defines("pkg.m.C.f.<lambda#1>", "pkg/m.py", 22, 22),
            defines("pkg.m.g", "pkg/m.py", 50, 60),
        ],
        package_roots=["pkg"],
    )


# ---- the naming bridge ---------------------------------------------------

def test_innermost_symbol_wins(index):
    """A call inside a lambda belongs to the lambda, not to the method.

    xarray-6461 is the whole reason: both patches rewrote a lambda body, and
    attributing its facts to the enclosing function would put gold's and
    candidate's changes on the same symbol with the same shape.
    """
    assert index.resolve("pkg/m.py", 22) == "pkg.m.C.f.<lambda#1>"
    assert index.resolve("pkg/m.py", 20) == "pkg.m.C.f"
    assert index.resolve("pkg/m.py", 12) == "pkg.m.C"


def test_line_outside_every_span_is_unresolved(index):
    assert index.resolve("pkg/m.py", 45) is None
    assert index.resolve("other/file.py", 20) is None


def test_module_fallback_is_only_for_module_level_facts(index):
    """`depends_on` anchors at line 1, above every definition in the file."""
    assert index.resolve("pkg/m.py", 1) is None
    assert index.resolve_or_module("pkg/m.py", 1) == "pkg.m"
    assert index.module_of("pkg/m.py") == "pkg.m"


def test_package_root_prefix_is_stripped():
    """`src/requests/api.py` is `requests.api`, the name you would import."""
    index = SpanIndex.from_facts(
        [defines("requests.api.get", "src/requests/api.py", 5, 9)],
        package_roots=["src/requests"],
    )
    assert index.module_of("src/requests/api.py") == "requests.api"


def test_files_are_the_libcst_universe(index):
    assert index.files() == ["pkg/m.py"]


def test_every_definition_with_a_duplicate_qname_is_seeded(tmp_path):
    """A property getter and setter must not compete for one seed span."""
    duplicate_index = SpanIndex.from_facts([
        defines("pkg.m.C", "pkg/m.py", 10, 45),
        defines("pkg.m.C.query", "pkg/m.py", 15, 20),
        defines("pkg.m.C.query", "pkg/m.py", 23, 24),
    ], package_roots=["pkg"])
    build = extractor(duplicate_index, seeds=("pkg.m.C.query",))

    _, _, spans = build._write_inputs(tmp_path)

    assert spans == [
        ("pkg/m.py", 15, 20),
        ("pkg/m.py", 23, 24),
    ]


def test_class_seed_stops_before_member_scopes(tmp_path):
    """A real class-body change must not seed all of its sibling methods."""
    class_index = SpanIndex.from_facts([
        defines("pkg.m.C", "pkg/m.py", 10, 45, symbol_type="class"),
        defines("pkg.m.C.first", "pkg/m.py", 15, 20, symbol_type="function"),
        defines("pkg.m.C.second", "pkg/m.py", 25, 30, symbol_type="function"),
    ], package_roots=["pkg"])
    build = extractor(class_index, seeds=("pkg.m.C", "pkg.m.C.first"))

    _, _, spans = build._write_inputs(tmp_path)

    assert spans == [
        ("pkg/m.py", 10, 14),
        ("pkg/m.py", 15, 20),
    ]


def test_changed_leaves_are_selected_before_arms_are_unioned(tmp_path):
    """A class change in one arm survives a method change in the other."""
    qclass = "pkg.m.C"
    qmethod = "pkg.m.C.__init__"

    def arm(class_hash: str, method_hash: str) -> FactSet:
        return FactSet([
            defines(qclass, "pkg/m.py", 10, 30, symbol_type="class",
                    semantic_body_hash=class_hash),
            defines(qmethod, "pkg/m.py", 15, 20, symbol_type="function",
                    semantic_body_hash=method_hash),
        ])

    arm("class-base", "method-base").write(tmp_path / "base" / "libcst_facts.json")
    arm("class-gold", "method-gold").write(tmp_path / "gold" / "libcst_facts.json")
    arm("class-candidate", "method-base").write(
        tmp_path / "candidate" / "libcst_facts.json"
    )

    assert _changed_symbols(tmp_path) == {qclass, qmethod}


def test_property_call_counts_are_reported_as_not_applicable():
    facts = FactSet([
        defines("pkg.m.C.value", "pkg/m.py", 15, 20,
                symbol_type="function", decorators="property"),
        defines("pkg.m.C.value", "pkg/m.py", 23, 24,
                symbol_type="function", decorators="value.setter"),
    ])

    assert _caller_counts_text(facts, "pkg.m.C.value", [], []) == (
        "N/A direct, N/A within depth 3 (property access is not a call edge)"
    )


def test_normal_function_call_counts_are_unchanged():
    facts = FactSet([
        defines("pkg.m.f", "pkg/m.py", 5, 9, symbol_type="function"),
    ])

    assert _caller_counts_text(facts, "pkg.m.f", ["pkg.m.a"], ["pkg.m.a", "pkg.m.b"]) == (
        "1 direct, 2 within depth 3"
    )


def test_query_cache_key_includes_expanded_seed_spans(index, tmp_path):
    """Changing one qname from one span to two must not reuse stale rows."""
    build = extractor(index)
    database = tmp_path / "db-test"
    files = tmp_path / "files.csv"
    first = tmp_path / "first-seeds.csv"
    second = tmp_path / "second-seeds.csv"
    files.write_text('"pkg/m.py"\n')
    first.write_text('"pkg/m.py",15,20\n')
    second.write_text('"pkg/m.py",15,20\n"pkg/m.py",23,24\n')

    assert build._query_cache_key("calls", database, first, files) != \
           build._query_cache_key("calls", database, second, files)


# ---- rows to facts -------------------------------------------------------

def extractor(index: SpanIndex, seeds=("pkg.m.C.f",)) -> CodeQLExtractor:
    return CodeQLExtractor(span_index=index, seed_qnames=list(seeds), binary=None)


def test_call_row_becomes_a_fact_with_both_ends_named(index):
    unresolved: dict[str, int] = {}
    fact = extractor(index)._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55,
         "calltype": "CallTypeNormalMethod", "calldirection": "outbound"},
        unresolved,
    )
    assert fact is not None
    assert fact.subject.qname == "pkg.m.C.f"
    assert fact.object.qname == "pkg.m.g"
    assert fact.attrs["calltype"] == "CallTypeNormalMethod"
    assert not unresolved


def test_unresolvable_endpoint_is_counted_not_dropped_silently(index):
    """A relation we cannot name must leave a trace.

    Returning None here is what makes it a Gap upstream. The counter is the
    evidence; an endpoint that simply disappeared would be an absence, and an
    absence is what this layer reads as drift.
    """
    unresolved: dict[str, int] = {}
    fact = extractor(index)._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "vendor/c.py", "oline": 3},
        unresolved,
    )
    assert fact is None
    assert unresolved == {"vendor/c.py": 1}


def test_named_object_needs_no_location(index):
    """`reads` names an attribute, which has no definition site."""
    fact = extractor(index)._to_fact(
        FactKind.READS, "reads",
        {"sfile": "pkg/m.py", "sline": 20, "oname": "self.columns",
         "readform": "attribute"},
        {},
    )
    assert fact.object.qname == "self.columns"
    assert fact.subject.span.file == "pkg/m.py"


def test_identity_excludes_the_anchor_line(index):
    """The same relation at a shifted line is the SAME fact.

    A patch that inserts three lines moves every anchor below it. If the line
    were part of identity, applying a patch would make every fact in the file
    look changed and the delta would be pure noise.
    """
    build = extractor(index)
    first = build._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55}, {})
    second = build._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/m.py", "sline": 29, "ofile": "pkg/m.py", "oline": 55}, {})
    assert first.identity() == second.identity()
    assert first.fact_id == second.fact_id
    assert first.subject.span.start_line != second.subject.span.start_line


def test_relations_are_possible_never_definite(index):
    """A resolved call target is a model of a dynamic language, not a fact.

    Same reason the kind is `statically_reachable_from` and not
    `reachable_from`: decorators, dynamic dispatch, registration and
    monkey-patching all make the stronger claim false.
    """
    fact = extractor(index)._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55}, {})
    assert fact.confidence == "possible"


def test_anchor_columns_do_not_become_attributes(index):
    fact = extractor(index)._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55,
         "calltype": "CallTypePlainFunction"}, {})
    assert set(fact.attrs) & ANCHOR_COLUMNS == set()
    assert fact.attrs == {"calltype": "CallTypePlainFunction"}


def test_test_file_endpoints_are_tagged_not_discarded():
    """Not every profile skips tests, so the tag is what keeps them separable.

    Gold patches never touch tests -- SWE-bench splits `patch` from
    `test_patch` -- so a candidate that does has widened its scope, and that
    asymmetry is worth keeping rather than filtering away.
    """
    index = SpanIndex.from_facts([
        defines("pkg.m.C.f", "pkg/m.py", 15, 30),
        defines("pkg.tests.test_m.test_f", "pkg/tests/test_m.py", 5, 9),
    ], package_roots=["pkg"])
    fact = extractor(index)._to_fact(
        FactKind.CALLS, "calls",
        {"sfile": "pkg/tests/test_m.py", "sline": 6, "ofile": "pkg/m.py", "oline": 20}, {})
    assert fact is not None
    assert fact.attrs["in_test_file"] == "true"


@pytest.mark.parametrize("path, expected", [
    ("pkg/tests/test_m.py", True),
    ("pkg/test/helpers.py", True),
    ("pkg/m_test.py", True),
    ("pkg/testing/util.py", True),
    ("pkg/contest/m.py", False),
    ("pkg/latest.py", False),
    ("django/db/models/query.py", False),
])
def test_test_file_detection(path, expected):
    assert looks_like_test(path) is expected


# ---- failure modes -------------------------------------------------------

def test_missing_cli_reports_gaps_not_an_empty_fact_set(index, tmp_path):
    """No CodeQL must never look like a repository with no relations."""
    from input.profile import Profile

    profile = Profile(repo="x/y", package_roots=["pkg"], hash_extensions=[".py"],
                      opaque_extensions=[], skip_dirs=[])
    build = CodeQLExtractor(span_index=index, seed_qnames=["pkg.m.C.f"],
                            cache_dir=tmp_path, binary=None)
    assert set(build.capabilities(profile).values()) == {"none"}

    result = build.run(tmp_path, profile)
    assert result.facts == []
    assert len(result.gaps) == 1
    gap = result.gaps[0]
    assert gap.severity == "absent"
    assert set(gap.kinds) == set(QUERY_KINDS.values())
    assert "not on PATH" in gap.reason


def test_no_seeds_is_a_pipeline_error_not_a_finding(index, tmp_path):
    from input.profile import Profile

    profile = Profile(repo="x/y", package_roots=["pkg"], hash_extensions=[".py"],
                      opaque_extensions=[], skip_dirs=[])
    build = CodeQLExtractor(span_index=index, seed_qnames=[], cache_dir=tmp_path,
                            binary="/nonexistent/codeql")
    result = build.run(tmp_path, profile)
    assert result.facts == []
    assert "no seed symbols" in result.gaps[0].reason


# ---- the decoder ---------------------------------------------------------

def test_decode_maps_columns_by_name():
    payload = json.dumps({"#select": {
        "columns": [{"name": "sfile"}, {"name": "sline"}, {"name": "oname"}],
        "tuples": [["pkg/m.py", 20, "self.x"]],
    }})
    assert _decode(payload) == [{"sfile": "pkg/m.py", "sline": 20, "oname": "self.x"}]


def test_decode_refuses_output_that_is_not_json():
    """The JVM prints a banner to stderr in some environments.

    Merging it into stdout put that line in front of the JSON, every query
    parsed to nothing, and the run reported a repository with no relations --
    silently. `_decode` returning None is what turns that into a Gap.
    """
    assert _decode("Picked up JAVA_TOOL_OPTIONS: -Dfoo\n{}") is None


def test_decode_handles_an_empty_result():
    payload = json.dumps({"#select": {"columns": [{"name": "sfile"}], "tuples": []}})
    assert _decode(payload) == []


# ---- passes: what produced the value at an argument ----------------------

def test_passes_row_carries_origin_in_attrs(index):
    """`origin` must be an ATTRIBUTE, not a span or a path.

    Attributes are part of fact identity, so a change in what produced a value
    surfaces as a different fact. That is the whole point of the kind: on
    django-14434 gold's patch changed `Call:Table` to `Attribute:db_table` at
    five call sites and every other kind reported nothing.
    """
    fact = extractor(index)._to_fact(
        FactKind.PASSES, "passes",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55,
         "argindex": 0, "origin": "Call:Table"},
        {},
    )
    assert fact.kind is FactKind.PASSES
    assert fact.subject.qname == "pkg.m.C.f"
    assert fact.object.qname == "pkg.m.g"
    assert fact.attrs == {"argindex": "0", "origin": "Call:Table"}


def test_a_changed_origin_is_a_different_fact(index):
    """Same caller, same callee, same argument index, different producer."""
    build = extractor(index)
    before = build._to_fact(
        FactKind.PASSES, "passes",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55,
         "argindex": 0, "origin": "Call:Table"}, {})
    after = build._to_fact(
        FactKind.PASSES, "passes",
        {"sfile": "pkg/m.py", "sline": 20, "ofile": "pkg/m.py", "oline": 55,
         "argindex": 0, "origin": "Attribute:db_table"}, {})
    assert before.identity() != after.identity()
    # ...but they correlate, so the differ pairs them as MODIFIED rather than
    # reporting an unrelated add and remove.
    from static_analysis.diff import correlation_key
    assert correlation_key(before) == correlation_key(after)


def test_passes_is_registered_as_a_query(index):
    from static_analysis.extractors.codeql import QUERY_KINDS
    assert QUERY_KINDS["passes"] is FactKind.PASSES
    assert (PACK_QUERIES / "passes.ql").exists()
