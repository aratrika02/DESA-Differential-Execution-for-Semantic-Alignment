"""Where the tools run.

ModalExecutor  the SWE-bench instance image in a Modal sandbox (Experiment 3's InstanceSandbox: network
               blocked, git history cleaned and checked before the agent starts). Search tools run with
               the image's base Python; scripts, tests and the tracer run in the instance's `testbed`
               environment.
LocalExecutor  a local directory, for offline tests only.

Nothing is written under the repository: scripts go to <work_dir>, traces to <trace_dir>,
Experiment 3's reproduction scripts to <repro_dir>.
"""

from __future__ import annotations

import base64
import json
import os
import posixpath
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
TOOLS_SRC = Path(__file__).resolve().parent / "sandbox_tools"


class Executor:
    repo_dir: str
    tools_dir: str
    work_dir: str
    repro_dir: str
    trace_dir: str
    tools_python: str        # python that runs acr_tool.py (3.8+)
    python: str              # the instance's own python (scripts, tests, tracer), used after env_prefix
    env_prefix: str          # shell prefix that activates the instance env and cd's to the repo

    def run(self, cmd: str, timeout: int = 120) -> dict:
        raise NotImplementedError

    def write_file(self, path: str, content: str) -> None:
        data = base64.b64encode(content.encode("utf-8")).decode()
        self.run(f"mkdir -p {shlex.quote(posixpath.dirname(path))} && echo {data} | base64 -d > {shlex.quote(path)}")

    def read_file(self, path: str, max_bytes: int = 20_000_000) -> Optional[str]:
        res = self.run(f"test -f {shlex.quote(path)} && head -c {max_bytes} {shlex.quote(path)}", timeout=120)
        return res["stdout"] if res["exit_code"] == 0 else None

    def install_tools(self) -> dict:
        for name in ("acr_tool.py", "tracer.py"):
            self.write_file(posixpath.join(self.tools_dir, name), (TOOLS_SRC / name).read_text(encoding="utf-8"))
        self.run(f"mkdir -p {self.work_dir} {self.repro_dir} {self.trace_dir}")
        env = f"ACR_ROOT={self.repo_dir} ACR_INDEX={self.tools_dir}/index.json"
        return self.run(f"{env} {self.tools_python} {self.tools_dir}/acr_tool.py build", timeout=600)

    def repo_status(self) -> str:
        return self.run("git status --porcelain=v1 --untracked-files=all", timeout=60)["stdout"].strip()

    def close(self) -> None:
        pass


class ModalExecutor(Executor):
    def __init__(self, instance_id: str, sandbox_cfg: dict, base_commit: str):
        sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))
        from sandbox import InstanceSandbox, history_is_clean  # noqa: E402  (Experiment 3 module)
        self._history_is_clean = history_is_clean
        self.cfg = sandbox_cfg
        self.base_commit = base_commit
        self.repo_dir = sandbox_cfg["repo_dir"]
        self.tools_dir, self.work_dir = "/tmp/sdsl_tools", "/tmp/sdsl_work"
        self.repro_dir, self.trace_dir = "/tmp/repro", "/tmp/sdsl_trace"
        self.tools_python = "$(ls /opt/miniconda3/bin/python3 2>/dev/null || command -v python3)"
        self.env_prefix = f"{sandbox_cfg['env_setup']}; cd {self.repo_dir}; "
        self.python = "python"
        self._ctx = InstanceSandbox(instance_id, sandbox_cfg)
        self.sb = self._ctx.__enter__()
        self.start_seconds = self.sb.start_seconds

    def prepare_history(self) -> dict:
        """Experiment 3's clean-and-check. Returns {"problems": [...], "head_vs_base": {...}}."""
        self.sb.clean_git_history()
        hb = self.sb.compare_to_base(self.base_commit)
        problems = self._history_is_clean(self.sb.git_state(), self.base_commit, hb,
                                          self.cfg.get("allowed_head_changes", ()))
        return {"problems": problems, "head_vs_base": hb}

    def run(self, cmd: str, timeout: int = 120) -> dict:
        try:
            return self.sb.run(cmd, timeout=timeout)
        except Exception as exc:     # sandbox exec timeout or error
            return {"cmd": cmd, "exit_code": None, "stdout": "", "stderr": f"[sandbox error: {exc}]",
                    "seconds": None}

    def close(self) -> None:
        self._ctx.__exit__(None, None, None)


class LocalExecutor(Executor):
    """Runs commands in a local copy of a repository (offline tests)."""

    def __init__(self, repo_dir: str, scratch: str, python: str = sys.executable):
        self.repo_dir = os.path.abspath(repo_dir)
        s = os.path.abspath(scratch)
        self.tools_dir, self.work_dir = f"{s}/tools", f"{s}/work"
        self.repro_dir, self.trace_dir = f"{s}/repro", f"{s}/trace"
        self.tools_python = shlex.quote(python)
        self.python = shlex.quote(python)
        self.env_prefix = f"cd {shlex.quote(self.repo_dir)}; "

    def prepare_history(self) -> dict:
        return {"problems": [], "head_vs_base": {}}

    def run(self, cmd: str, timeout: int = 120) -> dict:
        started = time.time()
        try:
            p = subprocess.run(["bash", "-c", cmd], cwd=self.repo_dir, capture_output=True, text=True,
                               timeout=timeout)
            return {"cmd": cmd, "exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
                    "seconds": round(time.time() - started, 1)}
        except subprocess.TimeoutExpired as e:
            return {"cmd": cmd, "exit_code": None, "stdout": e.stdout or "", "stderr": "[timeout]",
                    "seconds": round(time.time() - started, 1)}

    def repo_status(self) -> str:
        r = self.run("git status --porcelain=v1 --untracked-files=all 2>/dev/null", timeout=60)
        return r["stdout"].strip()


def py_fingerprint_local(repo: str, skip: set) -> dict:
    """sha256 per .py file (repo-relative), .git and build dirs skipped."""
    import hashlib
    out = {}
    for d, dirs, files in os.walk(repo):
        dirs[:] = [x for x in dirs if x not in (".git", "__pycache__", "build", "dist", ".tox")
                   and not x.endswith(".egg-info")]
        for f in files:
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(d, f), repo)
                if rel in skip:
                    continue
                with open(os.path.join(d, f), "rb") as h:
                    out[rel] = hashlib.sha256(h.read()).hexdigest()
    return out


FINGERPRINT_SNIPPET = r'''
import hashlib, json, os, sys
repo = sys.argv[1]; skip = set(json.loads(sys.argv[2])); out = {}
for d, dirs, files in os.walk(repo):
    dirs[:] = [x for x in dirs if x not in (".git", "__pycache__", "build", "dist", ".tox") and not x.endswith(".egg-info")]
    for f in files:
        if f.endswith(".py"):
            rel = os.path.relpath(os.path.join(d, f), repo)
            if rel in skip: continue
            out[rel] = hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()
print(json.dumps(out))
'''


def py_fingerprint_remote(ex: Executor, skip: set) -> dict:
    ex.write_file(f"{ex.tools_dir}/fingerprint.py", FINGERPRINT_SNIPPET)
    r = ex.run(f"{ex.tools_python} {ex.tools_dir}/fingerprint.py {shlex.quote(ex.repo_dir)} "
               f"{shlex.quote(json.dumps(sorted(skip)))}", timeout=300)
    try:
        return json.loads(r["stdout"].strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return {}


def compare_fingerprints(a: dict, b: dict) -> dict:
    only_a = sorted(set(a) - set(b))
    only_b = sorted(set(b) - set(a))
    diff = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    return {"same": not (only_a or only_b or diff), "only_local": only_a[:20], "only_sandbox": only_b[:20],
            "different": diff[:20], "n_local": len(a), "n_sandbox": len(b)}
