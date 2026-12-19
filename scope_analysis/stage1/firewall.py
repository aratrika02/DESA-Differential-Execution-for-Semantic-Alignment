"""Runtime firewall: Stage 1 may not open patch, test or result information.

A Python audit hook sees every file the process opens, every directory it
lists and every subprocess it starts.  While a `Firewall` is active, any such
access inside the project to something not on the allow-list raises
`FirewallViolation` immediately, and every allowed access is recorded so the
run can prove what it read.

Allow-list (relative to the project root), for instance ``ID``:

    work/ID/base/                       the unpatched tree
    cache/repos/*.git/worktrees/*/HEAD  base commit check (read directly, no git)
    outputs/static/ID/base/libcst_*     base structure facts (patch-independent)
    outputs/static/ID/base/meta.json
    outputs/scope/ID/                   Stage 1's own outputs (but not
                                        outputs/scope/ID/gold|candidate, which
                                        hold Stage 2's per-patch profiles)
    cache/scope/                        issue cache and Stage 1 model cache
    cache/codeql/                       issue-seeded CodeQL (db is the base tree)
    input/profiles/                     repository profiles
    logs/scope/                         readable logs
    the project's own source packages

Everything else in the project -- the gold and candidate trees, their static
outputs, the patch-seeded `base/codeql_*` files, `input_manifest.json`, the
dataset cache with gold patches, candidate patch caches -- is refused.
Paths outside the project (the Python installation, /tmp, ...) are allowed.
"""

from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_PACKAGES = ("scope_analysis", "static_analysis", "input", "intent_comparison")


class FirewallViolation(RuntimeError):
    pass


def _python_locations() -> list[Path]:
    import site
    import sysconfig
    places = {sys.prefix, sys.exec_prefix, sys.base_prefix}
    for key in ("stdlib", "platstdlib", "purelib", "platlib"):
        try:
            places.add(sysconfig.get_paths()[key])
        except KeyError:
            pass
    try:
        places.update(site.getsitepackages())
    except AttributeError:
        pass
    return [Path(os.path.realpath(p)) for p in places if p]


@dataclass
class Firewall:
    project_root: Path
    instance_id: str
    accessed: set[str] = field(default_factory=set)
    commands: list[str] = field(default_factory=list)

    stage_name = "Stage 1"
    refusal = "patch, test or result information must not reach Stage 1"

    def __post_init__(self):
        self.project_root = Path(self.project_root).resolve()
        prefixes, files, denied = self.rules(self.project_root, self.instance_id)
        self._allowed_prefixes = tuple(str(p) for p in (
            *prefixes,
            *(self.project_root / package for package in SOURCE_PACKAGES),
            # The interpreter and installed packages may live inside the
            # project (SDSL/.venv); imports must keep working.
            *_python_locations(),
        ))
        self._allowed_files = {str(f) for f in files}
        self._denied_prefixes = tuple(str(p) for p in denied)
        self._repos = str(self.project_root / "cache" / "repos")

    def rules(self, root: Path, iid: str):
        """(allowed directory prefixes, allowed files, denied prefixes).
        Denied prefixes win over allowed ones."""
        static_base = root / "outputs" / "static" / iid / "base"
        scope = root / "outputs" / "scope" / iid
        return (
            [root / "work" / iid / "base", scope, root / "cache" / "scope",
             root / "cache" / "codeql", root / "input" / "profiles", root / "logs" / "scope"],
            [static_base / "libcst_facts.json", static_base / "libcst_gaps.json",
             static_base / "meta.json"],
            # Stage 2 writes one profile per patch here.
            [scope / "gold", scope / "candidate"],
        )

    # ---- decisions -------------------------------------------------------

    def check(self, raw) -> None:
        """Raise unless `raw` (a path) may be accessed."""
        path = self._normalise(raw)
        if path is None:
            return
        if not self._inside_project(path):
            return
        if path == str(self.project_root):
            return            # cwd resolution and the like
        if self._allowed(path):
            self.accessed.add(os.path.relpath(path, self.project_root))
            return
        raise FirewallViolation(
            f"{self.stage_name} firewall: access to "
            f"{os.path.relpath(path, self.project_root)} is not allowed for "
            f"{self.instance_id} ({self.refusal})"
        )

    def _allowed(self, path: str) -> bool:
        for prefix in self._denied_prefixes:
            if path == prefix or path.startswith(prefix + os.sep):
                return False
        if path in self._allowed_files:
            return True
        for prefix in self._allowed_prefixes:
            if path == prefix or path.startswith(prefix + os.sep):
                return True
        # Base commit check reads worktrees/<name>/HEAD (and commondir) only.
        if path.startswith(self._repos + os.sep):
            parts = Path(path).parts
            if "worktrees" in parts and parts[-1] in {"HEAD", "commondir", "gitdir"}:
                return True
        return False

    def _inside_project(self, path: str) -> bool:
        root = str(self.project_root)
        return path == root or path.startswith(root + os.sep)

    @staticmethod
    def _normalise(raw) -> str | None:
        if isinstance(raw, int) or raw is None:
            return None
        if isinstance(raw, bytes):
            raw = os.fsdecode(raw)
        try:
            raw = os.fspath(raw)
        except TypeError:
            return None
        if not raw:
            return None
        return os.path.realpath(os.path.abspath(raw))

    # ---- activation ------------------------------------------------------

    def __enter__(self) -> "Firewall":
        _install_hook()
        _ACTIVE.stack.append(self)
        return self

    def __exit__(self, *exc) -> None:
        _ACTIVE.stack.remove(self)

    def report(self) -> dict:
        return {
            "files_accessed": sorted(self.accessed),
            "subprocesses": list(self.commands),
        }


class _Active(threading.local):
    def __init__(self):
        self.stack: list[Firewall] = []
        self.busy = False


_ACTIVE = _Active()
_HOOK_INSTALLED = False


def _install_hook() -> None:
    global _HOOK_INSTALLED
    if not _HOOK_INSTALLED:
        sys.addaudithook(_hook)       # audit hooks cannot be removed; it idles
        _HOOK_INSTALLED = True


def _hook(event: str, args) -> None:
    if not _ACTIVE.stack or _ACTIVE.busy:
        return
    if event not in {"open", "os.listdir", "os.scandir", "glob.glob",
                     "subprocess.Popen", "os.chdir"}:
        return
    _ACTIVE.busy = True               # our own checks call realpath; no recursion
    try:
        guard = _ACTIVE.stack[-1]
        if event == "subprocess.Popen":
            executable, argv, cwd = args[0], args[1], args[2]
            parts = [str(a) for a in (argv if isinstance(argv, (list, tuple)) else [argv])]
            guard.commands.append(" ".join(parts))
            if cwd:
                guard.check(cwd)
            for part in parts:
                # Options such as --source-root=/abs/path carry paths after '='.
                for piece in part.split("="):
                    if piece.startswith(os.sep):
                        guard.check(piece)
        elif event == "glob.glob" and args:
            pattern = os.fspath(args[0])
            cut = min((pattern.find(c) for c in "*?[" if c in pattern), default=-1)
            guard.check(pattern if cut < 0 else os.path.dirname(pattern[:cut]) or ".")
        elif args:
            guard.check(args[0])
    finally:
        _ACTIVE.busy = False
