"""Offline check of the git clean-up commands on a local repo with a planted
future commit (tag, annotated tag, branch, custom ref, remote). No Modal."""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

import sandbox  # noqa: E402


class LocalSandbox(sandbox.InstanceSandbox):
    def __init__(self, repo):
        self.cfg = {"repo_dir": repo}

    def run(self, cmd, timeout=120):
        r = subprocess.run(["bash", "-lc", cmd], cwd=self.cfg["repo_dir"],
                           capture_output=True, text=True)
        return {"cmd": cmd, "exit_code": r.returncode, "stdout": r.stdout,
                "stderr": r.stderr, "seconds": 0}


def make_repo(detached):
    d = tempfile.mkdtemp()
    subprocess.run(["bash", "-lc",
        "git init -q -b main && git config user.email a@b && git config user.name a"
        " && echo 1>f && git add f && git commit -qm base && echo 2>f && git commit -qam fix"
        " && git tag v2 && git tag -a v3 -m x && git branch future && git reset -q --hard HEAD~1"
        " && git remote add origin https://example.invalid/r && git update-ref refs/custom/leak future"
        + (" && git checkout -q --detach" if detached else "")], cwd=d, check=True)
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=d, capture_output=True,
                          text=True).stdout.strip()
    return d, base


def check(detached):
    repo, base = make_repo(detached)
    sb = LocalSandbox(repo)
    assert sandbox.history_is_clean(sb.git_state(), base)      # leak present
    assert sb.clean_git_history()["exit_code"] == 0
    assert sandbox.history_is_clean(sb.git_state(), base) == []  # leak gone, HEAD unchanged


def test_on_branch():
    check(False)


def test_detached_head():
    check(True)


def test_empty_commit_on_top_of_base_accepted():
    repo, base = make_repo(False)
    subprocess.run(["bash", "-lc", "git commit -q --allow-empty -m SWE-bench"], cwd=repo, check=True)
    sb = LocalSandbox(repo)
    assert sb.clean_git_history()["exit_code"] == 0
    hb = sb.compare_to_base(base)
    assert hb["tree_equal_to_base"] == "yes"
    assert sandbox.history_is_clean(sb.git_state(), base, hb) == []
    assert sandbox.history_is_clean(sb.git_state(), base) != []   # strict without comparison


def test_changed_files_on_top_of_base_refused():
    repo, base = make_repo(False)
    subprocess.run(["bash", "-lc", "echo z > f && git commit -qam change"], cwd=repo, check=True)
    sb = LocalSandbox(repo)
    sb.clean_git_history()
    assert sandbox.history_is_clean(sb.git_state(), base, sb.compare_to_base(base)) != []


def _image_commit(change_cmd):
    repo, base = make_repo(False)
    subprocess.run(["bash", "-lc", change_cmd + " && git add -A && git commit -qm SWE-bench"], cwd=repo, check=True)
    sb = LocalSandbox(repo)
    sb.clean_git_history()
    return sb, base


def test_allowed_root_file_accepted():
    sb, base = _image_commit("echo '[tox]' > tox.ini")
    hb = sb.compare_to_base(base)
    assert sandbox.head_changes(hb) == ["tox.ini"]
    assert sandbox.history_is_clean(sb.git_state(), base, hb, ["setup.py", "tox.ini"]) == []
    assert sandbox.history_is_clean(sb.git_state(), base, hb) != []          # not allowed by default


def test_source_or_nested_file_refused():
    for cmd in ("echo '[tox]' > tox.ini && echo z > f", "mkdir -p docs && echo x > docs/tox.ini"):
        sb, base = _image_commit(cmd)
        assert sandbox.history_is_clean(sb.git_state(), base, sb.compare_to_base(base),
                                        ["setup.py", "tox.ini"]) != []


def test_mode_only_changes_accepted():
    sb, base = _image_commit("chmod +x f")
    hb = sb.compare_to_base(base)
    assert hb["tree_equal_to_base"] == "no" and sandbox.head_changes(hb) == []
    assert sandbox.mode_only_changes(hb) == 1
    assert sandbox.history_is_clean(sb.git_state(), base, hb, ["setup.py", "tox.ini"]) == []


def test_mode_plus_content_change_refused_and_tox_ok():
    sb, base = _image_commit("chmod +x f && echo changed > f")
    assert sandbox.history_is_clean(sb.git_state(), base, sb.compare_to_base(base), ["tox.ini"]) != []
    sb, base = _image_commit("chmod +x f && echo '[tox]' > tox.ini")
    hb = sb.compare_to_base(base)
    assert sandbox.head_changes(hb) == ["tox.ini"] and sandbox.mode_only_changes(hb) == 1
    assert sandbox.history_is_clean(sb.git_state(), base, hb, ["tox.ini"]) == []
