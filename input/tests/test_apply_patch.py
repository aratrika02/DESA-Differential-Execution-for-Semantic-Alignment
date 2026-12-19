import subprocess
from pathlib import Path

import pytest

from input.git_ops import GitError, apply_patch

BASE = "a = 1\nb = 2\nc = 3\n\ndef f():\n    pass\n"


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "m.py").write_text(BASE)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def test_clean_patch_applies_strict(tmp_path):
    root = _repo(tmp_path)
    patch = ("--- a/m.py\n+++ b/m.py\n@@ -1,3 +1,4 @@\n a = 1\n b = 2\n+x = 9\n c = 3\n")
    assert apply_patch(root, patch) == "strict"
    assert "x = 9" in (root / "m.py").read_text()


def test_missing_trailing_blank_context_uses_recount(tmp_path):
    # Same shape as django__django-11292: context, added lines, context, and
    # the final blank context line lost, so the header (4 old lines) overcounts.
    root = _repo(tmp_path)
    patch = ("--- a/m.py\n+++ b/m.py\n@@ -1,4 +1,5 @@\n a = 1\n+x = 9\n b = 2\n c = 3\n")
    assert apply_patch(root, patch) == "recount"
    assert (root / "m.py").read_text() == "a = 1\nx = 9\nb = 2\nc = 3\n\ndef f():\n    pass\n"
    assert not (root / ".sdsl_patch.diff").exists()


def test_mismatched_context_still_fails(tmp_path):
    root = _repo(tmp_path)
    patch = ("--- a/m.py\n+++ b/m.py\n@@ -1,3 +1,4 @@\n a = 1\n b = 999\n+x = 9\n c = 3\n")
    with pytest.raises(GitError, match="--recount also failed"):
        apply_patch(root, patch)
    assert (root / "m.py").read_text() == BASE
