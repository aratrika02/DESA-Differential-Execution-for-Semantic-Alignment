"""The null-delta self-test, for the relational layer.

    python -m static_analysis.scripts.selftest_codeql_null pydata__xarray-6461

THE CHECK
---------
Analyse the same source twice, from two different directories, with two
separate CodeQL databases, and demand that the difference is empty.

Same reasoning as the LibCST null test, and more necessary rather than less.
The structural extractor reads one file at a time and never learns where the
tree sits; CodeQL builds a database from an absolute source root, records
locations against it, and hands back results whose row order is an
implementation detail of the evaluator. Three separate chances to leak
something that has nothing to do with the code.

TWO DATABASES, NOT ONE
----------------------
The database key is content-addressed, so pointing the extractor at a copy of
a tree would reuse the first database and the test would pass while proving
nothing. The tree hash is therefore overridden to force a genuine second
build. What is being tested is that two independent extractions of identical
source produce identical facts -- not that a cache works.

WHAT A FAILURE MEANS
--------------------
Any non-empty delta here is tool noise appearing as evidence. Since the whole
method reads a gold-versus-candidate difference as a finding, noise at this
level makes every finding downstream unfalsifiable: some differences would be
real and there would be no way to tell which.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from input.profile import load_profile
from static_analysis.diff import delta
from static_analysis.extractors.codeql import CodeQLExtractor, SpanIndex, find_codeql
from static_analysis.factset import FactSet
from static_analysis.normalize import audit, normalise


def run(instance_id: str, arm: str, outputs: Path, work: Path,
        cache: Path, binary: str | None) -> int:
    manifest = json.loads((work / instance_id / "input_manifest.json")
                          .read_text(encoding="utf-8"))
    profile = load_profile(manifest["repo"])
    static = outputs / "static" / instance_id

    facts_path = static / arm / "libcst_facts.json"
    if not facts_path.exists():
        print(f"run first: python -m static_analysis.cli extract {instance_id}",
              file=sys.stderr)
        return 2
    if not find_codeql(binary):
        print("codeql is not on PATH -- this test cannot run without it",
              file=sys.stderr)
        return 2

    index = SpanIndex.from_facts(FactSet.read(facts_path), profile.package_roots)
    seeds = _seeds(static)
    if not seeds:
        print(f"{instance_id}: no changed symbols, nothing to seed", file=sys.stderr)
        return 2

    source = Path(manifest["arms"][arm]["path"])
    print(f"== {instance_id} / {arm}   ({manifest['repo']})")
    print(f"   {len(seeds)} seed(s), source at {source.name}")

    results = []
    with tempfile.TemporaryDirectory(prefix="sdsl-null-") as temporary:
        for label in ("a", "b"):
            copy = Path(temporary) / label / source.name
            copy.parent.mkdir(parents=True)
            shutil.copytree(source, copy)
            extractor = CodeQLExtractor(
                span_index=index, seed_qnames=seeds, cache_dir=cache,
                binary=binary,
                # Distinct on purpose: force two real database builds.
                tree_hash=f"nulltest-{instance_id}-{arm}-{label}",
            )
            outcome = extractor.run(copy, profile)
            facts = FactSet(normalise(outcome.facts, copy))
            leaks = audit(facts)
            print(f"   copy {label}: {len(facts)} facts, {len(outcome.gaps)} gaps, "
                  f"{len(leaks)} leak(s), {outcome.seconds:.0f}s")
            for leak in leaks[:5]:
                print(f"       LEAK {leak}", file=sys.stderr)
            results.append((facts, leaks))

    (first, first_leaks), (second, second_leaks) = results
    difference = delta(first, second)

    if difference.is_empty() and not first_leaks and not second_leaks:
        print(f"\n   NULL TEST PASSED -- {len(first)} facts, byte-identical "
              f"from two directories and two databases")
        return 0

    print(f"\n   NULL TEST FAILED -- {difference.summary()}", file=sys.stderr)
    for fact in difference.added[:10]:
        print(f"       only in copy b: {fact.kind.value} {fact.subject.qname}"
              f" -> {fact.object.qname if fact.object else ''} {fact.attrs}",
              file=sys.stderr)
    for fact in difference.removed[:10]:
        print(f"       only in copy a: {fact.kind.value} {fact.subject.qname}"
              f" -> {fact.object.qname if fact.object else ''} {fact.attrs}",
              file=sys.stderr)
    for change in difference.modified[:10]:
        print(f"       differs: {change.before.subject.qname} "
              f"{change.changed_attrs()}", file=sys.stderr)
    return 1


def _seeds(static: Path) -> list[str]:
    """Leaf symbols either patch changed -- the same set `relate` uses."""
    from static_analysis.cli import _changed_symbols
    return sorted(_changed_symbols(static))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance_id")
    parser.add_argument("--arm", default="base")
    parser.add_argument("--outputs", default="outputs", type=Path)
    parser.add_argument("--work", default="work", type=Path)
    parser.add_argument("--cache", default="cache", type=Path)
    parser.add_argument("--codeql", default=None)
    args = parser.parse_args(argv)
    return run(args.instance_id, args.arm, args.outputs, args.work,
               args.cache, args.codeql)


if __name__ == "__main__":
    raise SystemExit(main())
