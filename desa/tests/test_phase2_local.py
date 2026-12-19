"""desa.phase2.changed_functions on a local repo (LocalExecutor)."""
import subprocess

from code_analysis.executor import LocalExecutor
from desa.phase2 import changed_functions

CORE = "def get_value(x):\n    return x\n\n\ndef other():\n    a = 1\n    b = 2\n    return a\n"


def diff(repo, new):
    (repo / "pkg" / "core.py").write_text(new)
    d = subprocess.run(["git", "diff"], cwd=repo, capture_output=True, text=True).stdout
    (repo / "pkg" / "core.py").write_text(CORE)
    return d


def test_changed_functions(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "core.py").write_text(CORE)
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "b"]):
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", *args], cwd=repo, check=True, capture_output=True)
    gold = diff(repo, CORE.replace("    return x\n", "    if x is None:\n        return 10\n    return x\n", 1))
    cand = diff(repo, CORE.replace("    b = 2\n", "") + "\n\ndef helper(x):\n    return x or 10\n")
    ex = LocalExecutor(str(repo), str(tmp_path / "scratch"))
    ch = changed_functions(ex, {"gold": gold, "candidate": cand})
    assert ch["gold"]["base"] == ["pkg/core.py::get_value"] and ch["gold"]["patched"] == ["pkg/core.py::get_value"]
    assert ch["candidate"]["base"] == ["pkg/core.py::other"]
    assert ch["candidate"]["patched"] == ["pkg/core.py::helper"]
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout == ""
