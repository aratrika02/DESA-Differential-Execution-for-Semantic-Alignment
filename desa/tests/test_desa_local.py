"""DESA steps 2 + 4 without Modal or an LLM: local git repo, gold / candidate patches, LocalExecutor."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from code_analysis.executor import LocalExecutor
from desa.keys import check, evaluate, validate_key
from desa.runner import run_version
from desa.validity import judge

BASE = "def get_value(x):\n    return x\n"
GOLD = "def get_value(x):\n    if x is None:\n        return 10\n    return x\n"
CAND = "def get_value(x):\n    return x or 10\n"

T1 = """from desa_obs import case, observe
from pkg.core import get_value
case("none", lambda: get_value(None))
case("five", lambda: get_value(5))
case("zero", lambda: get_value(0))
"""
T_BROKEN = "from desa_obs import case\nimport no_such_module\n"
T_FLAKY = "from desa_obs import observe\nimport random\nobserve('r', random.SystemRandom().random())\n"
T_WRONG = "from desa_obs import case\nfrom pkg.core import get_value\ncase('none', lambda: get_value(None))\n"
REPRO = "from pkg.core import get_value\nprint('value:', get_value(None))\n"

SUITE = [
    {"id": "R_repro", "category": "reproduction", "file": "repro/repro.py", "expectations": []},
    {"id": "T1", "category": "bug_revealing", "level": "behaviour", "basis": "stated", "file": "tests/T1.py",
     "expectations": [
         {"id": "X1", "kind": "must_change", "obs": "none", "on_fix": {"op": "eq", "value": 10},
          "on_buggy": {"op": "is_none"}},
         {"id": "X2", "kind": "must_not_break", "obs": "five", "on_fix": {"op": "eq", "value": 5}, "on_buggy": None},
         {"id": "X3", "kind": "must_not_break", "obs": "zero", "on_fix": {"op": "eq", "value": 0}, "on_buggy": None}]},
    {"id": "T_broken", "category": "bug_revealing", "level": "behaviour", "basis": "stated", "file": "tests/T_broken.py",
     "expectations": [{"id": "X1", "kind": "must_change", "obs": "a", "on_fix": {"op": "eq", "value": 1},
                       "on_buggy": {"op": "eq", "value": 0}}]},
    {"id": "T_flaky", "category": "contract", "level": "behaviour", "basis": "stated", "file": "tests/T_flaky.py",
     "expectations": [{"id": "X1", "kind": "must_not_break", "obs": "r", "on_fix": {"op": "not_none"}, "on_buggy": None}]},
    {"id": "T_wrong", "category": "bug_revealing", "level": "behaviour", "basis": "stated", "file": "tests/T_wrong.py",
     "expectations": [{"id": "X1", "kind": "must_change", "obs": "none", "on_fix": {"op": "eq", "value": 10},
                       "on_buggy": {"op": "raises", "value": "TypeError"}}]},   # wrong prediction: buggy returns None
]


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def world(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "core.py").write_text(BASE)
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "add", ".")
    git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "base")

    def diff(new):
        (repo / "pkg" / "core.py").write_text(new)
        d = subprocess.run(["git", "diff"], cwd=repo, capture_output=True, text=True).stdout
        (repo / "pkg" / "core.py").write_text(BASE)
        return d
    gold, cand = diff(GOLD), diff(CAND)
    cand += "diff --git a/scratch.py b/scratch.py\nnew file mode 100644\n--- /dev/null\n+++ b/scratch.py\n@@ -0,0 +1 @@\n+print(1)\n"
    logs = tmp_path / "logs" / "x__x-1"
    logs.mkdir(parents=True)
    (logs / "patch.diff").write_text(cand)
    suite_dir = tmp_path / "suite"
    for name, src in (("tests/T1.py", T1), ("tests/T_broken.py", T_BROKEN), ("tests/T_flaky.py", T_FLAKY),
                      ("tests/T_wrong.py", T_WRONG), ("repro/repro.py", REPRO)):
        (suite_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (suite_dir / name).write_text(src)
    cfg = {"runner": {"timeout": 60, "max_trace_events": 20000, "repeat_validity": 3},
           "paths": {"candidate_logs": str(tmp_path / "logs")}}
    import desa.runner as R
    R.ROOT = Path("/")                                     # candidate_logs path above is absolute

    def make(version):
        work = tmp_path / f"w_{version}"
        shutil.copytree(repo, work / "repo")
        ex = LocalExecutor(str(work / "repo"), str(work / "scratch"))
        ex.prepare_history = lambda: {"problems": []}
        R_INPUTS = str(work / "scratch" / "inputs")
        R.INPUTS_DIR, R.TOOLS_DIR, R.TRACE_DIR = R_INPUTS, str(work / "scratch" / "tools"), str(work / "scratch" / "trace")
        return ex
    inst = {"patch": gold, "base_commit": "x"}
    yield cfg, suite_dir, make, inst


def run(world, version, repeat=1, traced=False, inputs=SUITE):
    cfg, sdir, make, inst = world
    import desa.runner as R
    orig = R.sandbox_path
    R.sandbox_path = lambda x: str(Path(R.INPUTS_DIR) / x["file"])     # no /tmp/repro outside the sandbox
    try:
        return run_version(cfg, "x__x-1", version, sdir, inputs, repeat, traced, make_executor=lambda: make(version),
                           inst=inst)
    finally:
        R.sandbox_path = orig


def test_keys_ops_and_schema():
    obs = {"a": 1, "e": {"exception": "IndexError", "message": "x"}, "o": {"type": "Table"}, "s": "abc", "n": None}
    assert check({"op": "eq", "value": 1}, obs, "a") and check({"op": "raises", "value": "IndexError"}, obs, "e")
    assert check({"op": "raises", "value": None}, obs, "e") and not check({"op": "not_raises"}, obs, "e")
    assert check({"op": "type_is", "value": "Table"}, obs, "o") and check({"op": "contains", "value": "b"}, obs, "s")
    assert check({"op": "is_none"}, obs, "n") and check({"op": "eq", "value": 1}, obs, "missing") is None
    assert validate_key(SUITE[1]) == [] and validate_key(SUITE[0]) == []
    assert "no expectations" in validate_key({"category": "contract", "level": "behaviour", "basis": "stated"})


def test_validity_on_buggy(world):
    res = run(world, "buggy", repeat=3)
    assert "patch" not in res and set(res["inputs"]) == {x["id"] for x in SUITE}
    v = {x["id"]: judge(x, res["inputs"][x["id"]]) for x in SUITE}
    assert v["R_repro"]["kept"] and v["R_repro"]["exit_code"] == 0
    assert v["T1"]["kept"] and [e["valid"] for e in v["T1"]["expectations"]] == [True, True, True]
    assert not v["T_broken"]["kept"] and v["T_broken"]["reason"].startswith("broken")
    assert not v["T_flaky"]["kept"] and v["T_flaky"]["reason"].startswith("flaky")
    assert not v["T_wrong"]["kept"] and "fails for another reason" in v["T_wrong"]["expectations"][0]["reason"]


def test_gold_and_candidate(world):
    g = run(world, "gold", inputs=SUITE[:2])
    c = run(world, "candidate", inputs=SUITE[:2])
    assert g["patch"]["applied"] and g["patch"]["files"] == ["pkg/core.py"]
    assert c["patch"]["applied"] and c["patch"]["files"] == ["pkg/core.py"]           # scratch.py dropped
    eg = {e["id"]: e["on_fix"] for e in evaluate(SUITE[1], g["inputs"]["T1"]["runs"][0]["observations"])}
    ec = {e["id"]: e["on_fix"] for e in evaluate(SUITE[1], c["inputs"]["T1"]["runs"][0]["observations"])}
    assert eg == {"X1": True, "X2": True, "X3": True}
    assert ec == {"X1": True, "X2": True, "X3": False}          # candidate breaks get_value(0): `x or 10`
    assert "value: 10" in g["inputs"]["R_repro"]["runs"][0]["stdout"]


def test_traced_run_saves_trace(world):
    r = run(world, "gold", traced=True, inputs=SUITE[1:2])
    tr = r["inputs"]["T1"]["traced"]
    assert tr["tracer_summary"]["status"] == "completed" and tr["trace_gz_b64"]
    import base64, gzip
    events = [json.loads(l) for l in gzip.decompress(base64.b64decode(tr["trace_gz_b64"])).decode().splitlines()]
    assert any(e.get("fn", "").endswith("::get_value") for e in events if e.get("ev") == "call")


def test_traced_run_with_snapshot(world):
    cfg, sdir, make, inst = world
    import desa.runner as R
    orig = R.sandbox_path
    R.sandbox_path = lambda x: str(Path(R.INPUTS_DIR) / x["file"])
    try:
        r = run_version(cfg, "x__x-1", "gold", sdir, SUITE[1:2], 1, True, make_executor=lambda: make("gold"),
                        inst=inst, snapshot="get_value")
    finally:
        R.sandbox_path = orig
    import base64, gzip
    tr = r["inputs"]["T1"]["traced"]
    events = [json.loads(l) for l in gzip.decompress(base64.b64decode(tr["trace_gz_b64"])).decode().splitlines()]
    calls = [e for e in events if e.get("ev") == "call" and e.get("fn", "").endswith("::get_value")]
    assert [c["args"]["x"] for c in calls] == [None, 5, 0]       # snapshots of plain values are the values


def test_traced_run_with_state_and_dataflow(world):
    cfg, sdir, make, inst = world
    import desa.runner as R
    orig = R.sandbox_path
    R.sandbox_path = lambda x: str(Path(R.INPUTS_DIR) / x["file"])
    try:
        r = run_version(cfg, "x__x-1", "gold", sdir, SUITE[1:2], 1, True, make_executor=lambda: make("gold"),
                        inst=inst, state_functions="get_value", dataflow=True)
    finally:
        R.sandbox_path = orig
    import base64, gzip
    tr = r["inputs"]["T1"]["traced"]
    assert tr["tracer_summary"]["status"] == "completed"
    events = [json.loads(l) for l in gzip.decompress(base64.b64decode(tr["trace_gz_b64"])).decode().splitlines()]
    call = [e for e in events if e.get("ev") == "call" and e.get("fn", "").endswith("::get_value")][0]
    first = [e for e in events if e.get("ev") == "line" and e.get("fn", "").endswith("::get_value")][0]
    assert first["changed"] == {"x": "None"} and first["uses"] == {"x": call["id"]}
