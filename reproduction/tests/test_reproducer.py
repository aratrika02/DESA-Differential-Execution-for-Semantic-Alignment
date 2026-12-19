"""Reproducer loop + check, with a local repository and a scripted tool-calling model (no Modal, no API)."""
import copy
from pathlib import Path

import pytest

from code_analysis.executor import LocalExecutor
from code_analysis.tests.test_agent_loop import Scripted, turn
from code_analysis.tests.test_tools_local import make_repo
from reproduction.agent import Reproducer
from reproduction.cli import load_cfg

GOOD = ("from pkg.core import Box\n"
        "try:\n"
        "    Box(6).double()\n"
        "except ValueError as e:\n"
        "    print('ValueError:', e)\n"
        "    print('BUG_REPRODUCED')\n"
        "else:\n"
        "    print('BUG_NOT_REPRODUCED')\n")
SETUP_ERROR = "import no_such_module\n" + GOOD                       # 12663-like: fails before the bug code
DIRTY = "open('/REPO/pkg/new_file.py', 'w').write('x = 1')\n" + GOOD  # writes into the repository
FLAKY = ("import os\n"
         "n = int(open('count').read()) if os.path.exists('count') else 0\n"
         "open('count', 'w').write(str(n + 1))\n"
         "print('BUG_REPRODUCED' if n % 2 == 0 else 'BUG_NOT_REPRODUCED')\n")


@pytest.fixture
def rep(tmp_path):
    repo = make_repo(tmp_path / "repo")
    ex = LocalExecutor(str(repo), str(tmp_path / "scratch"))
    ex.install_tools()
    cfg = copy.deepcopy(load_cfg())
    cfg["check"]["timeout_seconds"] = 30
    inst = {"instance_id": "x", "problem_statement": "Box(6).double() raises ValueError: too big: 12"}
    return Reproducer(executor=ex, client=None, rc=None, cfg=cfg, instance=inst), repo


def write(name, content):
    return ("write_script", {"name": name, "content": content})


def runit(r, name):
    return ("run_python", {"script": f"{r.ex.work_dir}/{name}"})


def finish(path, status="reproduced"):
    return ("finish", {"script": path, "status": status, "summary": "s", "observed": "o"})


def test_reproduced_first_try(rep):
    r, repo = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(("search_method", {"m": "helper"})),
                         turn(write("repro.py", GOOD), ("run_python", {"script": f"{w}/repro.py"})),
                         turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "reproduced" and res["ended_by"] == "finish" and res["retries_used"] == 0
    chk = res["checks"][0]
    assert chk["passed"] and chk["consistent"] and len(chk["runs"]) == 3
    assert all(x["marker"] == "BUG_REPRODUCED" and x["exit_code"] == 0 for x in chk["runs"])
    assert "too big: 12" in chk["runs"][0]["stdout_tail"]
    assert Path(chk["copied_to"]).read_text() == GOOD and res["script"] == GOOD
    first = r.client.seen[0][1][1]["content"]
    assert "Box(6).double() raises" in first and "BUG_REPRODUCED" in first and "search_method" in first


def test_setup_error_fails_then_retry_fixes(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", SETUP_ERROR), runit(r, "repro.py")),
                         turn(finish(f"{w}/repro.py")),
                         turn(write("repro.py", GOOD), runit(r, "repro.py")),
                         turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "reproduced" and res["retries_used"] == 1 and len(res["checks"]) == 2
    bad = res["checks"][0]
    assert not bad["passed"] and bad["runs"][0]["marker"] is None and "ModuleNotFoundError" in bad["runs"][0]["stderr_tail"]
    fb = [m["content"] for m in res["messages"] if m["role"] == "user" and "FAILED" in (m["content"] or "")]
    assert fb and "Tries left: 1" in fb[0] and "ModuleNotFoundError" in fb[0]


def test_retries_exhausted(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", SETUP_ERROR), runit(r, "repro.py")), turn(finish(f"{w}/repro.py")),
                         turn(finish(f"{w}/repro.py")), turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "check_failed" and res["retries_used"] == 2 and len(res["checks"]) == 3


def test_not_reproduced_is_agents_word_no_retry(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", GOOD.replace("Box(6)", "Box(1)"))),
                         turn(finish(f"{w}/repro.py", "not_reproduced"))])
    res = r.run()
    assert res["status"] == "not_reproduced" and res["retries_used"] == 0
    assert res["checks"][0]["runs"][0]["marker"] == "BUG_NOT_REPRODUCED"


def test_repo_changes_undone(rep):
    r, repo = rep
    w = r.ex.work_dir
    before = r.ex.repo_status()
    r.client = Scripted([turn(write("repro.py", DIRTY.replace("/REPO", str(repo))), runit(r, "repro.py")),
                         turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "reproduced"
    assert any("new_file.py" in x for x in res["checks"][0]["repo_changes_undone"])
    assert not (repo / "pkg" / "new_file.py").exists() and r.ex.repo_status() == before


def test_flaky_script_not_consistent(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", FLAKY), runit(r, "repro.py")), turn(finish(f"{w}/repro.py")),
                         turn(finish(f"{w}/repro.py")), turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "check_failed" and not res["checks"][0]["consistent"]
    assert "not deterministic" in [m["content"] for m in res["messages"] if m["role"] == "user"][2]


def test_turn_budget_forces_finish(rep):
    r, _ = rep
    r.a["max_turns"] = 1
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", GOOD)), turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "reproduced" and res["turns_used"] == 1
    assert r.client.seen[1][0] == ["finish"] and r.client.choices[1]["function"]["name"] == "finish"


def test_unknown_script_path_and_missing_path(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(finish("/tmp/elsewhere.py")), turn(finish("")),
                         turn(write("repro.py", GOOD), runit(r, "repro.py")), turn(finish(f"{w}/repro.py"))])
    res = r.run()
    msgs = [m["content"] for m in res["messages"] if m["role"] == "user"]
    assert any("path returned by write_script" in m for m in msgs) and any("give the script path" in m for m in msgs)
    assert res["status"] == "reproduced"


def test_llm_error(rep):
    r, _ = rep
    r.client = Scripted([])
    res = r.run()
    assert res["status"] == "llm_error"


def test_finish_refused_until_script_was_run(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", GOOD)), turn(finish(f"{w}/repro.py")),     # not run: refused
                         turn(runit(r, "repro.py")), turn(finish(f"{w}/repro.py"))])
    res = r.run()
    msgs = [m["content"] for m in res["messages"] if m["role"] == "user"]
    assert any("has not been run since it was last written" in m for m in msgs)
    assert res["status"] == "reproduced" and len(res["checks"]) == 1


def test_rewrite_after_run_needs_new_run(rep):
    r, _ = rep
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", SETUP_ERROR), runit(r, "repro.py")),
                         turn(write("repro.py", GOOD)), turn(finish(f"{w}/repro.py")),           # changed, not rerun
                         turn(runit(r, "repro.py")), turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert res["status"] == "reproduced" and len(res["checks"]) == 1


def test_retry_after_turn_budget_used_up(rep):
    r, _ = rep
    r.a["max_turns"], r.a["retry_extra_turns"] = 1, 3
    w = r.ex.work_dir
    r.client = Scripted([turn(write("repro.py", SETUP_ERROR), runit(r, "repro.py")),   # turn 1 of 1
                         turn(finish(f"{w}/repro.py")),                                   # forced finish: check fails
                         turn(write("repro.py", GOOD), runit(r, "repro.py")),            # retry turn (extra)
                         turn(finish(f"{w}/repro.py"))])
    res = r.run()
    assert r.client.seen[1][0] == ["finish"]                         # budget used: finish only
    assert "write_script" in r.client.seen[2][0]                    # retry: tools offered again
    assert res["status"] == "reproduced" and res["retries_used"] == 1 and len(res["checks"]) == 2


def test_gold_check_verdicts(tmp_path):
    from reproduction.gold_check import check_instance, verdict
    import json as _j
    repo = make_repo(tmp_path / "repo")
    gold_patch = ("--- a/pkg/core.py\n+++ b/pkg/core.py\n@@ -12,4 +12,2 @@\n def helper(y):\n"
                  "-    if y > 10:\n-        raise ValueError('too big: %d' % y)\n     return y + 1\n")
    cfg = copy.deepcopy(load_cfg())
    cfg["check"]["timeout_seconds"] = 30
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    orig = __import__("reproduction.gold_check", fromlist=["x"]).load_instance
    import reproduction.gold_check as G
    G.load_instance = lambda cfg, iid: {"instance_id": iid, "base_commit": "x", "problem_statement": ""}
    try:
        for script, want in ((GOOD, "good"),
                             (GOOD.replace("except ValueError", "except Exception").replace("Box(6).double()", "Box(6).double(); raise RuntimeError('x')"), "still_reproduces_on_gold"),
                             ("from pkg.core import helper\nhelper(20)\nprint('BUG_REPRODUCED')\n", "not_reproduced")):
            subprocess_reset = __import__("subprocess").run(["git", "checkout", "--", "."], cwd=repo)
            (run_dir / "reproduce.py").write_text(script)
            ex = LocalExecutor(str(repo), str(tmp_path / "scratch"))
            ex.close = lambda: None
            r = check_instance(cfg, "x", 2, make_executor=lambda: (ex, gold_patch), run_dir=run_dir)
            assert r["gold_patch_applied"]["applied"], r["gold_patch_applied"]
            assert r["verdict"] == want, (want, r["verdict"], r["gold"][0] if r["gold"] else None)
            __import__("subprocess").run(["git", "apply", "-R", "-"], input=gold_patch, text=True, cwd=repo)
        assert _j.loads((run_dir / "gold_check.json").read_text())["note"].startswith("grader-side")
    finally:
        G.load_instance = orig
    assert verdict([{"marker": "BUG_REPRODUCED", "exit_code": 0}], [{"marker": None, "exit_code": 1}], True) == "breaks_on_gold"


def test_second_attempt_note_from_own_summary(rep):
    r, _ = rep
    r2 = Reproducer(executor=r.ex, client=None, rc=None, cfg=r.cfg, instance=r.instance,
                    previous_summary="Ran the exact steps on SQLite; nothing failed.")
    m = r2.first_message()
    assert "EARLIER ATTEMPT" in m and "Ran the exact steps on SQLite; nothing failed." in m
    assert "Try variants of the reported scenario" in m
    assert "EARLIER ATTEMPT" not in r.first_message()


def test_second_attempt_config():
    cfg = load_cfg()
    assert set(cfg["agent"]["second_attempt_on"]) == {"not_reproduced", "environment_failure"}


def test_status_path_first_line_stripped():
    from reproduction.agent import status_path
    assert status_path("M pkg/core.py") == "pkg/core.py"          # first line after the executor's strip()
    assert status_path(" M pkg/core.py") == "pkg/core.py"
    assert status_path("?? new.py") == "new.py"
    assert status_path("R  old.py -> new.py") == "new.py"
