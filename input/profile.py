"""Stage 1 -- repository profile.

One small YAML file per repository, telling the layer where the code lives and
what to expect.  A new repository means a new YAML file, never new code.  That
is what makes this layer work on any SWE-bench instance rather than only the
ones you hand-worked.

Auto-detection fills in a draft.  You hand-check it and commit it.  Profiles
are never regenerated silently, because a profile that changes between runs
would make fingerprints change between runs.
"""

from __future__ import annotations

import configparser
import re
from pathlib import Path

import yaml

from .models import Profile

PROFILE_DIR = Path(__file__).parent / "profiles"

DEFAULT_SKIP_DIRS = [
    ".git", ".github", "docs", "doc", "examples", "benchmarks",
    "build", "dist", ".tox", ".venv", "node_modules",
]

COMPILED_EXTENSIONS = [".pyx", ".pxd", ".pxi", ".c", ".cpp", ".cc", ".h"]


class ProfileNotFound(Exception):
    pass


def profile_path(repo: str) -> Path:
    """`django/django` -> profiles/django.yaml"""
    return PROFILE_DIR / f"{repo.split('/')[-1]}.yaml"


def load_profile(repo: str) -> Profile:
    path = profile_path(repo)
    if not path.exists():
        raise ProfileNotFound(
            f"no profile for {repo} at {path}\n"
            f"run: python -m input.cli detect-profile {repo} --repo-path <checkout>"
        )
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile = Profile(**data)
    if profile.repo != repo:
        raise ValueError(f"{path} declares repo={profile.repo!r}, expected {repo!r}")
    return profile


def save_profile(profile: Profile) -> Path:
    path = profile_path(profile.repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = profile.model_dump()
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# auto-detection
# --------------------------------------------------------------------------

def _packages_from_pyproject(root: Path) -> list[str]:
    text = (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
    names: list[str] = []
    for pattern in (r'^\s*name\s*=\s*["\']([^"\']+)["\']',
                    r'packages\s*=\s*\[([^\]]*)\]'):
        for match in re.finditer(pattern, text, re.MULTILINE):
            chunk = match.group(1)
            names.extend(re.findall(r'["\']([A-Za-z_][\w.]*)["\']', chunk) or [chunk])
    return names


def _packages_from_setup_cfg(root: Path) -> list[str]:
    parser = configparser.ConfigParser()
    try:
        parser.read(root / "setup.cfg", encoding="utf-8")
        return [parser["metadata"]["name"]]
    except Exception:
        return []


def _packages_from_setup_py(root: Path) -> list[str]:
    text = (root / "setup.py").read_text(encoding="utf-8", errors="replace")
    match = re.search(r'name\s*=\s*["\']([^"\']+)["\']', text)
    return [match.group(1)] if match else []


def detect_profile(repo: str, repo_path: Path) -> Profile:
    """Draft a profile by looking at the checkout.  Review before committing."""
    repo_path = Path(repo_path)

    candidates: list[str] = []
    if (repo_path / "pyproject.toml").exists():
        candidates += _packages_from_pyproject(repo_path)
    if (repo_path / "setup.cfg").exists():
        candidates += _packages_from_setup_cfg(repo_path)
    if (repo_path / "setup.py").exists():
        candidates += _packages_from_setup_py(repo_path)

    # A package root must actually be a directory containing Python.
    package_roots: list[str] = []
    for name in candidates:
        for variant in (name, name.replace("-", "_"), name.replace(".", "/")):
            directory = repo_path / variant
            if directory.is_dir() and any(directory.rglob("*.py")):
                if variant not in package_roots:
                    package_roots.append(variant)
                break

    # Fallback: any top-level directory with an __init__.py.
    if not package_roots:
        for child in sorted(repo_path.iterdir()):
            if child.is_dir() and (child / "__init__.py").exists():
                if child.name not in DEFAULT_SKIP_DIRS:
                    package_roots.append(child.name)

    if not package_roots:
        raise ValueError(
            f"could not find a package root in {repo_path}. "
            "Write the profile by hand."
        )

    # Which compiled-source extensions are actually present?
    present = {p.suffix for p in repo_path.rglob("*") if p.suffix in COMPILED_EXTENSIONS}
    opaque = sorted(present)

    skip = [d for d in DEFAULT_SKIP_DIRS if (repo_path / d).exists()]

    return Profile(
        repo=repo,
        package_roots=package_roots,
        hash_extensions=sorted({".py", ".pyi", *opaque}),
        opaque_extensions=opaque,
        skip_dirs=skip,
        notes="auto-detected draft -- review before committing",
    )


# --------------------------------------------------------------------------
# file walking (used by hashing, and later by the extractors)
# --------------------------------------------------------------------------

def iter_files(
    root: Path,
    extensions: list[str],
    skip_dirs: list[str],
    package_roots: list[str] | None = None,
) -> list[Path]:
    """Every file under `root` matching `extensions`, sorted, skips applied.

    Sorted output matters: the fingerprint must not depend on filesystem order,
    which differs between machines and even between runs.

    `skip_dirs` matches a directory name at any depth.  `.git` is always
    skipped regardless of what the profile says.
    """
    root = Path(root)
    skip = set(skip_dirs) | {".git"}
    allowed = set(extensions)

    if package_roots:
        search_roots = [root / p for p in package_roots]
    else:
        search_roots = [root]

    found: set[Path] = set()
    for search_root in search_roots:
        if not search_root.exists():
            continue
        for path in search_root.rglob("*"):
            if not path.is_file() or path.suffix not in allowed:
                continue
            if any(part in skip for part in path.relative_to(root).parts[:-1]):
                continue
            found.add(path)

    return sorted(found, key=lambda p: p.relative_to(root).as_posix())


def is_skipped(relative_path: str, skip_dirs: list[str]) -> bool:
    """Would this repo-relative path be excluded from the fingerprint?"""
    skip = set(skip_dirs) | {".git"}
    return any(part in skip for part in Path(relative_path).parts[:-1])
