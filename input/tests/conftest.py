"""Shared test fixtures.

Everything here runs offline against a small synthetic repository.  Cloning
Django to test that patches apply would be slow and would make the test suite
depend on the network, so we build a miniature repo with the same shape.

The tests that genuinely need real SWE-bench data are marked `real_data` and
skip themselves when the cache is absent.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from input.models import Profile


def git(args, cwd):
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def synthetic_repo(tmp_path) -> Path:
    """A tiny git repo with a package, a stub file, and a Cython file."""
    root = tmp_path / "origin"
    (root / "mypkg").mkdir(parents=True)
    (root / "docs").mkdir()

    (root / "mypkg" / "__init__.py").write_text("from .core import compute\n")
    (root / "mypkg" / "core.py").write_text(
        "def compute(x):\n"
        "    if x > 0:\n"
        "        return x * 2\n"
        "    return 0\n"
    )
    (root / "mypkg" / "core.pyi").write_text("def compute(x: int) -> int: ...\n")
    (root / "mypkg" / "fast.pyx").write_text("def fast(x): return x\n")
    (root / "docs" / "guide.py").write_text("# documentation example\n")
    (root / "setup.py").write_text("from setuptools import setup\nsetup(name='mypkg')\n")

    git(["init", "-q", "-b", "main"], root)
    git(["config", "user.email", "t@t"], root)
    git(["config", "user.name", "t"], root)
    git(["add", "-A"], root)
    git(["commit", "-q", "-m", "initial"], root)
    return root


@pytest.fixture
def synthetic_commit(synthetic_repo) -> str:
    return git(["rev-parse", "HEAD"], synthetic_repo).strip()


@pytest.fixture
def synthetic_profile() -> Profile:
    return Profile(
        repo="test/mypkg",
        package_roots=["mypkg"],
        hash_extensions=[".py", ".pyi", ".pyx"],
        opaque_extensions=[".pyx"],
        skip_dirs=["docs"],
    )


PATCH_PY = """\
diff --git a/mypkg/core.py b/mypkg/core.py
--- a/mypkg/core.py
+++ b/mypkg/core.py
@@ -1,4 +1,4 @@
 def compute(x):
-    if x > 0:
+    if x >= 0:
         return x * 2
     return 0
"""

# The patch that motivated `hash_extensions` being wider than what we analyse.
# It touches ONLY a stub file.  If the fingerprint covered just .py, base and
# gold would fingerprint identically and the layer would think nothing applied.
PATCH_PYI_ONLY = """\
diff --git a/mypkg/core.pyi b/mypkg/core.pyi
--- a/mypkg/core.pyi
+++ b/mypkg/core.pyi
@@ -1 +1 @@
-def compute(x: int) -> int: ...
+def compute(x: float) -> float: ...
"""

PATCH_COMMENT_ONLY = """\
diff --git a/mypkg/core.py b/mypkg/core.py
--- a/mypkg/core.py
+++ b/mypkg/core.py
@@ -1,4 +1,5 @@
 def compute(x):
+    # Restore the projection behaviour described in the issue.
     if x > 0:
         return x * 2
     return 0
"""
