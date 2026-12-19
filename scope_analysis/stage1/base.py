"""Locate and verify the base tree, and load its structure facts.

Nothing here reads `input_manifest.json` (it lists the files each patch
changed) or runs git (the shared object store contains the fix commits).  The
base commit is checked by reading the worktree's HEAD file directly.
"""

from __future__ import annotations

from pathlib import Path

from static_analysis.factset import FactSet

from .schema import IssueRecord


def base_root(project_root: Path, instance_id: str) -> Path:
    return Path(project_root) / "work" / instance_id / "base"


def base_head(root: Path, project_root: Path) -> str | None:
    """Commit checked out in a git worktree, read from its HEAD file."""
    dot_git = Path(root) / ".git"
    if dot_git.is_dir():
        head_file = dot_git / "HEAD"
    elif dot_git.is_file():
        text = dot_git.read_text(encoding="utf-8").strip()
        if not text.startswith("gitdir:"):
            return None
        gitdir = Path(text.split(":", 1)[1].strip())
        if not gitdir.exists():
            # The project folder moved (or is mounted elsewhere): re-anchor the
            # recorded path at this project's cache/repos directory.
            marker = "/cache/repos/"
            raw = str(gitdir)
            if marker not in raw:
                return None
            gitdir = Path(project_root) / "cache" / "repos" / raw.split(marker, 1)[1]
        head_file = gitdir / "HEAD"
    else:
        return None
    if not head_file.exists():
        return None
    head = head_file.read_text(encoding="utf-8").strip()
    return None if head.startswith("ref:") else head


def verify_base(issue: IssueRecord, root: Path, project_root: Path) -> dict:
    head = base_head(root, project_root)
    if head is None:
        return {"status": "unverifiable", "head": None,
                "reason": "the base worktree HEAD could not be read"}
    expected = issue.base_commit.strip().lower()
    ok = head.lower().startswith(expected) or expected.startswith(head.lower())
    return {"status": "verified" if ok else "mismatch", "head": head}


def load_base_facts(project_root: Path, instance_id: str, root: Path, profile,
                    out_dir: Path) -> tuple[FactSet, str]:
    """Base LibCST facts: reuse the static layer's (patch-independent) file,
    otherwise extract the base tree here."""
    static = Path(project_root) / "outputs" / "static" / instance_id / "base" / "libcst_facts.json"
    if static.exists():
        return FactSet.read(static), "outputs/static/{}/base/libcst_facts.json".format(instance_id)
    cached = Path(out_dir) / "base_libcst_facts.json"
    if cached.exists():
        return FactSet.read(cached), f"outputs/scope/{instance_id}/base_libcst_facts.json"
    from static_analysis.extractors.cst import LibCSTExtractor
    from static_analysis.normalize import normalise
    result = LibCSTExtractor().run(root, profile)
    facts = FactSet(normalise(result.facts, root))
    facts.write(cached)
    return facts, f"outputs/scope/{instance_id}/base_libcst_facts.json"
