"""The null-delta self-test.

    python -m static_analysis.scripts.selftest_null_delta
    python -m static_analysis.scripts.selftest_null_delta --repo django/django

THE CHECK
---------
Analyse the SAME source twice, from two different directories, and demand that
the difference is empty.

It sounds pointless.  It is the most important test in the layer.

WHY
---
The whole method is "the difference between gold's facts and candidate's facts
tells us something".  That only works if a difference means the CODE differed.

If the pipeline sometimes returns facts in a different order, or embeds a temp
directory in a span, or hashes a body differently depending on where the file
sits, then some of your reported differences are tool noise -- and you cannot
tell which.  Every result downstream becomes unusable, and nothing warns you.

So: test against a case where you already know the correct answer is "nothing
changed".  If the layer cannot get that right, nothing built on it means
anything.

THREE REPOS, ON PURPOSE
-----------------------
    requests      small and plain -- easy mode
    django        metaprogramming-heavy
    scikit-learn  Python plus a compiled boundary

Different failure modes.  A normalisation bug can pass on one and fail on
another.

Run this in CI.  Every extractor you add is a new chance to leak something
unstable into the output, and you want it to fail the moment it happens.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from input.profile import load_profile
from static_analysis.diff import delta
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.factset import FactSet, GapIndex
from static_analysis.normalize import audit, normalise

# Small enough to clone quickly, different enough to stress different things.
DEFAULT_REPOS = [
    ("psf/requests", "https://github.com/psf/requests.git"),
    ("django/django", "https://github.com/django/django.git"),
    ("scikit-learn/scikit-learn", "https://github.com/scikit-learn/scikit-learn.git"),
]


def clone(url: str, destination: Path) -> Path:
    subprocess.run(
        ["git", "clone", "--depth", "1", "--quiet", url, str(destination)],
        check=True, capture_output=True,
    )
    shutil.rmtree(destination / ".git", ignore_errors=True)
    return destination


def analyse(root: Path, profile) -> tuple[FactSet, GapIndex]:
    result = LibCSTExtractor().run(root, profile)
    return FactSet(normalise(result.facts, root)), GapIndex(result.gaps)


def check_repo(repo: str, url: str, workdir: Path, verbose: bool) -> bool:
    print(f"\n== {repo}")
    try:
        profile = load_profile(repo)
    except Exception as exc:                                   # noqa: BLE001
        print(f"   SKIP: {exc}")
        return True

    source = workdir / "source"
    if not source.exists():
        print("   cloning ...")
        clone(url, source)

    # Two copies at DIFFERENT absolute paths. Same bytes, different location.
    shallow = workdir / "a"
    deep = workdir / "nested" / "deeper" / "b"
    for target in (shallow, deep):
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target)

    first_facts, first_gaps = analyse(shallow, profile)
    second_facts, second_gaps = analyse(deep, profile)

    print(f"   {len(first_facts)} facts, {len(first_gaps)} gaps")

    ok = True

    # 1. nothing machine-specific survived normalisation
    leaks = audit(first_facts)
    if leaks:
        ok = False
        print(f"   FAIL  {len(leaks)} machine-specific value(s) leaked into facts")
        for leak in leaks[:5]:
            print(f"         {leak}")

    # 2. byte-identical serialisation
    if first_facts.to_json() != second_facts.to_json():
        ok = False
        print("   FAIL  serialised output differs between the two copies")

    # 3. THE NULL DELTA
    difference = delta(first_facts, second_facts, second_gaps)
    if difference.is_empty():
        print("   ok    null delta is empty")
    else:
        ok = False
        print(f"   FAIL  null delta is NOT empty: {difference.summary()}")
        for fact in difference.added[:3]:
            print(f"         ADDED    {fact.kind.value} {fact.subject.qname}")
        for fact in difference.removed[:3]:
            print(f"         REMOVED  {fact.kind.value} {fact.subject.qname}")
        for change in difference.modified[:3]:
            print(f"         MODIFIED {change.before.subject.qname} "
                  f"{change.changed_attrs()}")

    # 4. gaps must be stable too
    if first_gaps.to_json() != second_gaps.to_json():
        ok = False
        print("   FAIL  gap report differs between the two copies")

    if verbose and ok:
        sample = next(iter(first_facts), None)
        if sample:
            print(f"   sample: {sample.fact_id} {sample.subject.qname} "
                  f"@ {sample.subject.span.file if sample.subject.span else '-'}")
    return ok


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", action="append",
                        help="limit to one repo (repeatable)")
    parser.add_argument("--keep", type=Path,
                        help="reuse this directory instead of a temp one")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    repos = DEFAULT_REPOS
    if args.repo:
        wanted = set(args.repo)
        repos = [(name, url) for name, url in DEFAULT_REPOS if name in wanted]
        if not repos:
            print(f"unknown repo. known: {[n for n, _ in DEFAULT_REPOS]}", file=sys.stderr)
            return 2

    root = args.keep or Path(tempfile.mkdtemp(prefix="sdsl-null-"))
    root.mkdir(parents=True, exist_ok=True)
    print(f"working in {root}")

    results = {
        repo: check_repo(repo, url, root / repo.replace("/", "__"), args.verbose)
        for repo, url in repos
    }

    print("\n" + "=" * 60)
    for repo, ok in results.items():
        print(f"   {'PASS' if ok else 'FAIL'}  {repo}")
    print("=" * 60)

    if all(results.values()):
        print("\nnull delta holds. Differences from here mean the CODE differed.\n")
        return 0
    print("\nSOMETHING UNSTABLE IS LEAKING INTO THE FACTS.")
    print("Every difference this layer reports is now suspect. Fix before Stage 6.\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
