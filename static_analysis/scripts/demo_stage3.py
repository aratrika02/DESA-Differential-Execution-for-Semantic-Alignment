"""Show what Stage 3's rules do, with printed output.

    python -m static_analysis.scripts.demo_stage3

Optional -- the test suite already proves all of this. This just makes the
behaviour visible if you want to see it rather than read assertions.
"""

from __future__ import annotations

from static_analysis.factset import FactSet, GapIndex
from static_analysis.keys import database_key, evidence_key, profile_hash, query_key
from static_analysis.schema import Fact, FactKind, Gap, Observation, Span, Symbol

LIBCST = Observation(tool="libcst", tool_version="1.1.0")


def rule(number: int, title: str) -> None:
    print()
    print("=" * 74)
    print(f"RULE {number}: {title}")
    print("=" * 74)


def call(name: str, target: str, line: int) -> Fact:
    return Fact(
        kind=FactKind.CALLS,
        subject=Symbol(qname=name, span=Span(file="m.py", start_line=line, end_line=line + 1)),
        object=Symbol(qname=target),
        relation="calls",
        observations=(LIBCST,),
    )


# --------------------------------------------------------------------------
def demo_identity() -> None:
    rule(1, "Line numbers are not a difference")

    print("\nA file has 40 function calls. A patch inserts 3 lines at the top,")
    print("so every one of them shifts down by 3.\n")

    before = FactSet(call(f"m.f{i}", "m.helper", 10 + i) for i in range(40))
    after = FactSet(call(f"m.f{i}", "m.helper", 13 + i) for i in range(40))

    differing = before.identities() ^ after.identities()
    print(f"  facts that differ: {len(differing)}")
    print("  ^ zero. A line shift is not a behaviour change.")

    print("\nNow one call is actually retargeted (m.f7 now calls something else):\n")
    changed = FactSet(
        call(f"m.f{i}", "m.NEW_helper" if i == 7 else "m.helper", 13 + i)
        for i in range(40)
    )
    added = changed.identities() - before.identities()
    removed = before.identities() - changed.identities()
    for identity in added:
        print(f"  ADDED    {identity[1]} -> {identity[2]}")
    for identity in removed:
        print(f"  REMOVED  {identity[1]} -> {identity[2]}")
    print("\n  ^ exactly one real change, found among 40 shifted facts.")

    print("\nSpans are still stored -- they are evidence, just not identity:")
    one = next(iter(before))
    print(f"  {one.fact_id}  {one.subject.qname}  at {one.subject.span.file}"
          f":{one.subject.span.start_line}")
    print(f"  same fact after the shift -> {next(iter(after)).fact_id}   (identical id)")


# --------------------------------------------------------------------------
def demo_gaps() -> None:
    rule(2, "Blindness is a Gap, not a missing Fact")

    print("\nscikit-learn's real work happens in Cython (.pyx). No Python")
    print("analyser can read it, so evidence chains END at that boundary.\n")

    gaps = GapIndex([
        Gap(tool="codeql", kinds=(FactKind.CALLS,),
            scope="sklearn.cluster._k_means_common",
            severity="absent", reason="call enters Cython extension"),
        Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
            scope="xarray.core.computation",
            severity="degraded", reason="Unknown from **kwargs passthrough"),
    ])

    print("Suppose a fact is present in base and missing in candidate.")
    print("Before calling it REMOVED, the differ asks: could we even see it?\n")

    for kind, qname in [
        (FactKind.CALLS, "sklearn.cluster._k_means_common.update"),
        (FactKind.CALLS, "sklearn.tree.DecisionTree.fit"),
        (FactKind.RETURNS_TYPE, "xarray.core.computation.where"),
    ]:
        severity = gaps.worst_severity(kind, qname)
        if severity == "absent":
            verdict = "INDETERMINATE  (no evidence can exist here)"
        elif severity == "degraded":
            verdict = "INDETERMINATE  (we saw less than we wanted)"
        else:
            verdict = "REMOVED        (a real difference)"
        print(f"  {qname:<46} {verdict}")

    print("\n  ^ without this check, a Cython boundary reads as a deletion")
    print("    and you report drift that does not exist.")

    print("\nA gap on a module covers everything inside it:")
    print(f"  gap scope:  sklearn.cluster._k_means_common")
    print(f"  blind for   sklearn.cluster._k_means_common.update  -> "
          f"{gaps.is_blind(FactKind.CALLS, 'sklearn.cluster._k_means_common.update')}")

    print("\nAnd a gap only covers the fact kinds it names:")
    print(f"  calls at xarray.core.computation.where        -> "
          f"{gaps.is_blind(FactKind.CALLS, 'xarray.core.computation.where')}")
    print(f"  returns_type at xarray.core.computation.where -> "
          f"{gaps.is_blind(FactKind.RETURNS_TYPE, 'xarray.core.computation.where')}")


# --------------------------------------------------------------------------
def demo_near_patch() -> None:
    rule(3, "Gaps only matter near the patch")

    gaps = GapIndex([
        Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
            scope="sphinx.ext.autodoc.Documenter.filter_members",
            severity="degraded", reason="Unknown"),
        Gap(tool="pyright", kinds=(FactKind.RETURNS_TYPE,),
            scope="sphinx.util.osutil.relpath",
            severity="degraded", reason="Unknown"),
    ])

    print("\n'143 unknown types somewhere in Sphinx' tells you nothing.")
    print("'Unknown type at the exact expression the patch changed' is a finding.\n")

    changed = ["sphinx.ext.autodoc.Documenter.filter_members"]
    print(f"  the patch changed: {changed[0]}\n")
    for gap in gaps.mark_near_patch(changed):
        flag = "NEAR PATCH  <- report this" if gap.near_patch else "background noise"
        print(f"  {gap.scope:<50} {flag}")


# --------------------------------------------------------------------------
def demo_merge() -> None:
    rule(4, "Two tools finding the same thing is one fact, not two")

    from_libcst = call("m.f", "m.helper", 10)
    from_codeql = from_libcst.model_copy(update={
        "observations": (Observation(tool="codeql", tool_version="2.15.0", query="calls.ql"),),
        "confidence": "definite",
    })

    merged = FactSet([from_libcst, from_codeql])
    only = next(iter(merged))
    print(f"\n  two inputs -> {len(merged)} fact")
    print(f"  tools recorded: {sorted(o.tool for o in only.observations)}")
    print(f"  confidence:     {only.confidence}  (agreement raises it)")


# --------------------------------------------------------------------------
def demo_keys() -> None:
    rule(5, "A profile change invalidates the cache")

    print("\nThis is the astropy__astropy-14995 lesson. Adding 'examples' to")
    print("skip_dirs moved the fingerprint from 1034 files to 1023.")
    print("Nothing broke -- but the two runs stopped being comparable.\n")

    base = {
        "repo": "astropy/astropy",
        "package_roots": ["astropy"],
        "hash_extensions": [".py", ".pyi", ".pyx", ".c", ".h"],
        "opaque_extensions": [".pyx", ".c", ".h"],
        "skip_dirs": [".git", ".github", "docs"],
        "public_api_policy": {"include_exported_symbols": True},
    }
    widened = {**base, "skip_dirs": [".git", ".github", "docs", "examples"]}
    annotated = {**base, "notes": "reviewed 2026-09-06"}

    print(f"  original profile      {profile_hash(base)}")
    print(f"  + examples skipped    {profile_hash(widened)}   <- different, cache misses")
    print(f"  + a note added        {profile_hash(annotated)}   <- same, notes are not settings")

    print("\nCodeQL uses two keys so editing a query does not rebuild the database:\n")
    db = database_key("tree-abc", base, "2.15.0", "py-1.0")
    print(f"  database (tree+profile+versions)   {db}")
    print(f"  query with calls.ql v1             {query_key(db, 'packA', ['m.f'])}")
    print(f"  query with calls.ql v2             {query_key(db, 'packB', ['m.f'])}")
    print(f"  database key after query edit      {database_key('tree-abc', base, '2.15.0', 'py-1.0')}")
    print("\n  ^ query key changed, database key did not. Django DB builds take")
    print("    minutes; you do not want to redo one because you edited a query.")


# --------------------------------------------------------------------------
def demo_added_file() -> None:
    rule(6, "Some facts need no analyser at all")

    print("\nFrom your own run of astropy__astropy-14995:")
    print("  gold      changed 1 file")
    print("  candidate changed 2 -- it left a reproduce.py scratch script\n")

    facts = FactSet([
        Fact(kind=FactKind.ADDS_FILE, subject=Symbol(qname="reproduce.py"),
             confidence="definite"),
    ])
    for fact in facts:
        print(f"  {fact.fact_id}  {fact.kind.value}  {fact.subject.qname}"
              f"  ({fact.confidence})")
    print("\n  ^ deterministic, free, and a real difference in what the patch")
    print("    does to the repository. Whether it counts as SEMANTIC drift is")
    print("    Stage 6's call -- it is a scope difference.")


def main() -> int:
    print("\nStage 3 data model -- what the rules actually do")
    demo_identity()
    demo_gaps()
    demo_near_patch()
    demo_merge()
    demo_keys()
    demo_added_file()
    print("\n" + "=" * 74)
    print("All of the above is pinned by tests: python -m pytest static_analysis/tests -q")
    print("=" * 74 + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
