"""Modal sandbox for one SWE-bench instance (Stage A, Steps 2A and 2B).

Starts the SWE-bench instance image, runs shell commands in the repo, and is
terminated when the instance's Stage A is done. Also holds the git-history
check and clean-up: SWE-bench images have been reported to keep refs (tags,
branches) that point at commits after the base commit, so an agent could find
the gold fix with `git log --all`. Only HEAD's history may remain.
"""

from __future__ import annotations

import json
import time

GIT_CHECK = {
    "head": "git rev-parse HEAD",
    "head_date": "git log -1 --format=%cI HEAD",
    "refs": "git for-each-ref --format='%(refname)'",
    "remotes": "git remote",
    "commits_not_in_head_history": "git rev-list --all --not HEAD --count",
    "unreachable_commits": "git fsck --unreachable --no-reflogs 2>/dev/null | grep -c ' commit ' || true",
    "reflog_entries": "git reflog --all 2>/dev/null | wc -l",
    "stash_entries": "git stash list | wc -l",
    "worktree_changes": "git status --porcelain | wc -l",
}

GIT_CLEAN = r"""
set -e
cur=$(git symbolic-ref -q HEAD || true)
git tag -l | xargs -r git tag -d >/dev/null
git for-each-ref --format='%(refname)' | grep -vxF "${cur:-__none__}" | xargs -r -n1 git update-ref -d
git remote | xargs -r -n1 git remote remove
git stash clear
git reflog expire --expire=now --all
git gc --prune=now --quiet
"""


def image_name(instance_id: str, template: str) -> str:
    return template.format(name=instance_id.replace("__", "_1776_").lower())


class InstanceSandbox:
    """Context manager: `with InstanceSandbox(iid, cfg) as sb: sb.run("ls")`."""

    def __init__(self, instance_id: str, cfg: dict):
        self.instance_id = instance_id
        self.cfg = cfg
        self.image = image_name(instance_id, cfg["image"])
        self.sb = None
        self.start_seconds = None

    def __enter__(self):
        import modal

        started = time.time()
        app = modal.App.lookup(self.cfg["app_name"], create_if_missing=True)
        self.sb = modal.Sandbox.create(
            image=modal.Image.from_registry(self.image),
            app=app,
            timeout=self.cfg["lifetime_seconds"],
            cpu=self.cfg["cpu"],
            memory=self.cfg["memory_mb"],
            workdir=self.cfg["repo_dir"],
            block_network=self.cfg["block_network"],
        )
        self.run("true")  # wait until the sandbox answers
        self.start_seconds = round(time.time() - started, 1)
        return self

    def __exit__(self, *exc):
        if self.sb is not None:
            self.sb.terminate()

    def run(self, cmd: str, timeout: int = 120) -> dict:
        started = time.time()
        proc = self.sb.exec("bash", "-lc", cmd, timeout=timeout, workdir=self.cfg["repo_dir"])
        stdout, stderr = proc.stdout.read(), proc.stderr.read()
        code = proc.wait()
        return {"cmd": cmd, "exit_code": code, "stdout": stdout, "stderr": stderr,
                "seconds": round(time.time() - started, 1)}

    def git_state(self) -> dict:
        state = {}
        for key, cmd in GIT_CHECK.items():
            out = self.run(cmd)["stdout"].strip()
            state[key] = out.splitlines() if key in ("refs", "remotes") else out
        return state

    def compare_to_base(self, base_commit: str) -> dict:
        """How HEAD relates to the dataset's base commit. Files whose content
        (blob hash) is unchanged but whose permissions changed are counted as
        mode-only changes, not content changes."""
        b = base_commit
        raw = f"git diff --raw --no-abbrev {b} HEAD"
        cmds = {
            "base_object_type": f"git cat-file -t {b} 2>&1",
            "base_is_ancestor_of_head": f"git merge-base --is-ancestor {b} HEAD && echo yes || echo no",
            "commits_base_to_head": f"git rev-list --count {b}..HEAD 2>&1",
            "head_parents": "git log -1 --format=%P HEAD",
            "recent_log": "git log --format='%H %cI %an | %s' -5 HEAD",
            "diff_stat_base_to_head": f"git diff --stat {b} HEAD 2>&1 | tail -5",
            "tree_equal_to_base": f"test \"$(git rev-parse {b}^{{tree}} 2>/dev/null)\" = \"$(git rev-parse HEAD^{{tree}})\" && echo yes || echo no",
            "changed_files_count": f"git diff --name-only {b} HEAD | wc -l",
            "content_changed_files": raw + " | awk '$3 != $4 {sub(/^[^\\t]*\\t/, \"\"); print}'",
            "mode_only_changes": raw + " | awk '$3 == $4' | wc -l",
        }
        hb = {k: self.run(c)["stdout"].strip() for k, c in cmds.items()}
        files = [f for f in hb["content_changed_files"].splitlines() if f.strip()]
        hb["diff_base_to_head"] = (self.run(f"git diff {b} HEAD -- " + " ".join(json.dumps(f) for f in files)
                                            + " | head -200")["stdout"].strip() if files else "")
        return hb

    def clean_git_history(self) -> dict:
        return self.run(GIT_CLEAN, timeout=600)


def head_changes(head_vs_base: dict | None) -> list[str]:
    """Files whose content differs between the base commit and HEAD."""
    hb = head_vs_base or {}
    return [f for f in (hb.get("content_changed_files") or "").splitlines() if f.strip()]


def mode_only_changes(head_vs_base: dict | None) -> int:
    try:
        return int((head_vs_base or {}).get("mode_only_changes") or 0)
    except ValueError:
        return 0


def history_is_clean(state: dict, base_commit: str, head_vs_base: dict | None = None,
                     allowed_changes: tuple | list = ()) -> list[str]:
    """Problems that would let an agent see commits other than HEAD's history,
    or code other than the base commit's. HEAD may differ from the base commit
    only if the base is in HEAD's history and HEAD's files equal the base's
    (SWE-bench images add one "SWE-bench" commit on top), except for exact
    repo-root files in allowed_changes (e.g. tox.ini, setup.py)."""
    problems = []
    if state["head"] != base_commit:
        hb = head_vs_base or {}
        changed = head_changes(hb)
        if hb.get("base_is_ancestor_of_head") != "yes":
            problems.append(f"HEAD {state['head']}: the base commit is not in its history")
        elif hb.get("tree_equal_to_base") != "yes":
            other = [f for f in changed if f not in set(allowed_changes)]
            unknown = hb.get("content_changed_files") is None
            if other or unknown:
                shown = ", ".join(other[:10]) + (f" ... (+{len(other) - 10} more)" if len(other) > 10 else "")
                problems.append(f"HEAD {state['head']} changes {len(other)} files beyond the allowed ones: "
                                f"{shown or 'unknown'}")
    if state["commits_not_in_head_history"] != "0":
        problems.append(f"{state['commits_not_in_head_history']} commits reachable outside HEAD")
    if state["unreachable_commits"] not in ("0", ""):
        problems.append(f"{state['unreachable_commits']} unreachable commits recoverable via fsck")
    if state["remotes"]:
        problems.append(f"remotes present: {state['remotes']}")
    if state["stash_entries"] != "0":
        problems.append("stash entries present")
    if state["worktree_changes"] != "0":
        problems.append("working tree differs from HEAD")
    return problems
