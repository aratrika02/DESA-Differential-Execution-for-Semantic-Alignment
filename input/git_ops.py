"""Thin wrappers around git, plus a unified-diff parser.

Everything shells out to the real git binary rather than using a library, so
what happens here is exactly what you would see if you ran the commands
yourself.  When something breaks you can copy the failing command from the
error message and run it by hand.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


class GitError(Exception):
    pass


def run_git(args: list[str], cwd: Path | None = None, check: bool = True) -> str:
    command = ["git", *args]
    result = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )
    if check and result.returncode != 0:
        raise GitError(
            f"command failed: {' '.join(command)}\n"
            f"cwd: {cwd}\n"
            f"exit: {result.returncode}\n"
            f"stderr:\n{result.stderr.strip()}"
        )
    return result.stdout


def clone_bare(repo_url: str, destination: Path) -> Path:
    """Cache one bare clone per repository.  Worktrees hang off it.

    A bare clone has no working files, just the git history.  We make three
    cheap worktrees from it instead of three full clones -- Django is ~400MB
    and you do not want three copies of the history per instance.
    """
    # Absolute: git commands below run with cwd set elsewhere, and a
    # relative path would resolve against that cwd instead of yours.
    destination = Path(destination).resolve()
    if destination.exists() and (destination / "HEAD").exists():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    run_git(["clone", "--bare", "--quiet", repo_url, str(destination)])
    return destination


def fetch_commit(bare_repo: Path, commit: str) -> None:
    """Make sure the commit exists locally; fetch it if the clone is shallow."""
    try:
        run_git(["cat-file", "-e", f"{commit}^{{commit}}"], cwd=bare_repo)
    except GitError:
        run_git(["fetch", "--quiet", "origin", commit], cwd=bare_repo)


def add_worktree(bare_repo: Path, target: Path, commit: str) -> Path:
    """Check out `commit` into `target` as a detached worktree.

    IMPORTANT: `target` is made absolute first.  This command runs with
    cwd=<bare repo>, so a relative path like "work/x/gold" would be created
    inside the bare repo rather than where you meant.  That failure is silent:
    the tree you asked for simply never appears, and fingerprinting an absent
    directory returns the hash of nothing.
    """
    bare_repo = Path(bare_repo).resolve()
    target = Path(target).resolve()

    # Git keeps its OWN registry of worktrees inside the bare repo, separate
    # from the folders on disk.  Deleting a folder by hand (or with rmtree)
    # leaves a stale registration behind, and the next `worktree add` fails
    # with "missing but already registered worktree".
    #
    # So prune ALWAYS, not only when the folder is still there.
    run_git(["worktree", "prune"], cwd=bare_repo, check=False)
    if target.exists():
        remove_worktree(bare_repo, target)
    target.parent.mkdir(parents=True, exist_ok=True)

    try:
        run_git(["worktree", "add", "--detach", "--quiet", str(target), commit],
                cwd=bare_repo)
    except GitError:
        # Last resort: prune again and force.  Recoverable bookkeeping state,
        # not a real problem -- but we only reach here if the clean path failed.
        run_git(["worktree", "prune"], cwd=bare_repo, check=False)
        run_git(["worktree", "add", "--detach", "--force", "--quiet",
                 str(target), commit], cwd=bare_repo)

    # Guard: prove the worktree actually landed where we asked.
    if not target.is_dir() or not (target / ".git").exists():
        raise GitError(
            f"worktree was not created at {target}\n"
            f"bare repo: {bare_repo}\n"
            "This usually means a relative path leaked into a git call."
        )
    return target


def remove_worktree(bare_repo: Path, target: Path) -> None:
    bare_repo, target = Path(bare_repo).resolve(), Path(target).resolve()
    run_git(["worktree", "remove", "--force", str(target)], cwd=bare_repo, check=False)
    if Path(target).exists():
        import shutil
        shutil.rmtree(target, ignore_errors=True)
    run_git(["worktree", "prune"], cwd=bare_repo, check=False)


def apply_patch(worktree: Path, patch_text: str) -> str:
    """Apply a unified diff to a worktree; return how it was applied.

    We use `git apply` with no fuzz allowed.  If the patch does not apply
    cleanly we want a hard failure, not a best-effort guess -- a fuzzily
    applied patch produces evidence for code nobody wrote.

    One narrow exception, still without fuzz: if the strict apply fails, retry
    once with `--recount`, which ignores the line counts in the hunk headers
    but still requires every context and removed line to match exactly.  It
    exists for stored patches that lost a trailing blank context line
    (django__django-11292: header says 6 old lines, the file has 5), which
    strict git rejects as "corrupt patch" while the SWE-bench harness applied
    it.  `git apply` is atomic, so a failed strict attempt leaves no changes.

    Returns "strict" or "recount".  Callers record it in the manifest.
    """
    worktree = Path(worktree).resolve()
    if not worktree.is_dir():
        raise GitError(f"cannot apply patch: worktree does not exist at {worktree}")
    patch_file = worktree / ".sdsl_patch.diff"
    patch_file.write_text(patch_text, encoding="utf-8")
    try:
        try:
            run_git(["apply", "--verbose", "--whitespace=nowarn", str(patch_file)],
                    cwd=worktree)
            return "strict"
        except GitError as strict_error:
            try:
                run_git(["apply", "--verbose", "--recount", "--whitespace=nowarn",
                         str(patch_file)], cwd=worktree)
            except GitError as recount_error:
                raise GitError(f"{strict_error}\n\nretry with --recount also failed:\n"
                               f"{recount_error}") from strict_error
            return "recount"
    finally:
        patch_file.unlink(missing_ok=True)


# Files the operating system or Python drops into a folder on its own.  These
# are not code changes, but git reports them as untracked files, which would
# otherwise make check 3 ("patch claims == git reality") fail.
#
# macOS Finder writes .DS_Store into any folder you browse.  Simply looking at
# the worktree in Finder is enough to trigger it.
JUNK_NAMES = frozenset({
    ".DS_Store", "._.DS_Store", "Thumbs.db", "desktop.ini",
    ".sdsl_patch.diff", ".Spotlight-V100", ".Trashes", ".fseventsd",
})

JUNK_SUFFIXES = frozenset({".pyc", ".pyo", ".orig", ".rej", ".swp", ".swo"})

JUNK_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})


def is_junk(relative_path: str) -> bool:
    """Is this an OS/tool artefact rather than a real source change?"""
    path = Path(relative_path)
    if path.name in JUNK_NAMES or path.suffix in JUNK_SUFFIXES:
        return True
    return any(part in JUNK_DIRS for part in path.parts)


def clean_junk(worktree: Path) -> tuple[str, ...]:
    """Delete OS/tool artefacts from a worktree.  Returns what was removed."""
    worktree = Path(worktree).resolve()
    removed: list[str] = []
    for path in worktree.rglob("*"):
        if ".git" in path.parts:
            continue
        relative = path.relative_to(worktree).as_posix()
        if path.is_file() and is_junk(relative):
            path.unlink(missing_ok=True)
            removed.append(relative)
    return tuple(sorted(removed))


def changed_files(worktree: Path) -> tuple[str, ...]:
    """Files modified in the worktree relative to its checked-out commit.

    OS and tool artefacts are filtered out -- see JUNK_NAMES above.  Without
    this, browsing the folder in Finder makes verification fail with a
    confusing "changed but not named in patch: ['django/.DS_Store']".
    """
    modified = run_git(["diff", "--name-only", "HEAD"], cwd=worktree).split()
    untracked = run_git(
        ["ls-files", "--others", "--exclude-standard"], cwd=worktree
    ).split()
    everything = set(modified) | set(untracked)
    return tuple(sorted(p for p in everything if not is_junk(p)))


def head_commit(worktree: Path) -> str:
    return run_git(["rev-parse", "HEAD"], cwd=worktree).strip()


# --------------------------------------------------------------------------
# diff parsing
# --------------------------------------------------------------------------

_DIFF_GIT = re.compile(r"^diff --git a/(?P<a>.+?) b/(?P<b>.+)$", re.MULTILINE)
_PLUS_FILE = re.compile(r"^\+\+\+ (?:b/)?(?P<path>.+?)\s*$", re.MULTILINE)
_MINUS_FILE = re.compile(r"^--- (?:a/)?(?P<path>.+?)\s*$", re.MULTILINE)


def files_in_patch(patch_text: str) -> tuple[str, ...]:
    """Which files does this diff claim to touch?

    Used to cross-check what git actually changed.  Two independent readings
    of the same fact: if they disagree, something applied wrong.
    """
    paths: set[str] = set()
    for match in _DIFF_GIT.finditer(patch_text):
        paths.add(match.group("b"))
        paths.add(match.group("a"))
    if not paths:
        for regex in (_PLUS_FILE, _MINUS_FILE):
            for match in regex.finditer(patch_text):
                paths.add(match.group("path"))
    return tuple(sorted(p for p in paths if p not in {"/dev/null"}))