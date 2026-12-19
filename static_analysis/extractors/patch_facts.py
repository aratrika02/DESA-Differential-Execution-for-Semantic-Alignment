"""Facts that need no analyser.

Whether a patch ADDS or REMOVES files is knowable from the patch itself.  No
parsing, no inference, fully deterministic -- so it is `definite` confidence
and it never has a gap.

WHERE THIS CAME FROM
--------------------
astropy__astropy-14995.  The gold patch changed one file.  The candidate
changed two: the same file, plus a `reproduce.py` scratch script the agent
left at the repository root.  Base fingerprinted 1034 files, candidate 1035.

That is a real difference in what the patch does to the repository, and it
costs nothing to detect.  It also generalises the deferred Stage 3 finding
that `candidate_extraneous_new_files` only matched new .py files at the repo
root -- here any new file at any path is caught.

Whether a stray script counts as SEMANTIC drift is Stage 6's call.  It is a
scope difference, which is what the scope judge exists for.  Stage 4 reports
it and takes no view.
"""

from __future__ import annotations

from pathlib import Path

from ..schema import Fact, FactKind, Observation, Symbol

TOOL = "patch"


def file_facts(
    base_files: set[str],
    arm_files: set[str],
    tool_version: str = "1",
) -> list[Fact]:
    """Compare two file listings and emit adds_file / removes_file."""
    observation = Observation(tool=TOOL, tool_version=tool_version)
    facts: list[Fact] = []

    for path in sorted(arm_files - base_files):
        facts.append(Fact(
            kind=FactKind.ADDS_FILE,
            subject=Symbol(qname=path),
            relation="adds_file",
            attrs={"suffix": Path(path).suffix or "-",
                   "at_repo_root": "true" if "/" not in path else "false"},
            confidence="definite",
            observations=(observation,),
        ))

    for path in sorted(base_files - arm_files):
        facts.append(Fact(
            kind=FactKind.REMOVES_FILE,
            subject=Symbol(qname=path),
            relation="removes_file",
            attrs={"suffix": Path(path).suffix or "-",
                   "at_repo_root": "true" if "/" not in path else "false"},
            confidence="definite",
            observations=(observation,),
        ))

    return facts


def listing(root, profile) -> set[str]:
    """Every file the profile says counts, as repo-relative paths."""
    from input.profile import iter_files
    root = Path(root)
    return {
        p.relative_to(root).as_posix()
        for p in iter_files(root, profile.hash_extensions, profile.skip_dirs)
    }
