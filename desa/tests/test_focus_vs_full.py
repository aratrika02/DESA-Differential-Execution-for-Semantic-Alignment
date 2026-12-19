"""compare_focus_full.py on real py-tracer traces (full vs focused) of a small package, and the printed line."""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "desa" / "sandbox_tools"
WHEELS = sorted((ROOT / "cache" / "desa" / "wheels").glob("jsonpickle-4.1.1-*.whl"))

M = '''def helper(x):
    if x < 0:
        raise ValueError("neg")
    return x * 2

def hint(x):
    try:
        y = helper(x)
    except ValueError:
        y = 0
    return y + 1

def outer(xs):
    total = 0
    for x in xs:
        total += hint(x)
    return total

def unrelated():
    return [i for i in range(3)]
'''


@pytest.mark.skipif(not WHEELS or sys.version_info < (3, 8), reason="needs the jsonpickle 4.1.1 wheel")
def test_compare_focus_full(tmp_path):
    sp, repo = tmp_path / "sp", tmp_path / "repo"
    zipfile.ZipFile(WHEELS[0]).extractall(sp)
    shutil.copytree(ROOT / "third_party" / "py-tracer" / "tracer", sp / "tracer")
    for n in ("run_pytracer.py", "compare_focus_full.py"):
        shutil.copy(TOOLS / n, sp / n)
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "m.py").write_text(M)
    (repo / "run.py").write_text("from pkg.m import outer, unrelated\nprint(outer([1, -2, 3]))\nprint(unrelated())\n")
    focus = tmp_path / "focus.json"
    focus.write_text(json.dumps(["pkg.m:hint", "pkg.m:outer"]))
    env = {"PYTHONPATH": str(repo), "PATH": "/usr/bin:/bin"}
    subprocess.run([sys.executable, str(sp / "run_pytracer.py"), str(tmp_path / "full.jsonl"), "run.py"],
                   cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run([sys.executable, str(sp / "run_pytracer.py"), str(tmp_path / "focus.jsonl"), "run.py"],
                   cwd=repo, env=dict(env, DESA_ALLOWED=str(focus)), check=True, capture_output=True)
    r = subprocess.run([sys.executable, str(sp / "compare_focus_full.py"), str(tmp_path / "focus.jsonl"),
                        str(tmp_path / "full.jsonl"), str(focus)], check=True, capture_output=True, text=True)
    out = json.loads(r.stdout.split("COMPARE:", 1)[1])
    g, a = out["regions"], out["agreement"]
    n_focus = sum(1 for _ in open(tmp_path / "focus.jsonl"))
    assert g["focus"]["events"] == n_focus                       # full has everything focus has on focus fns
    assert g["below_focus"]["functions"] == ["pkg.m:helper"]     # the callee focus mode skips
    assert g["below_focus"]["exceptions"] == {"ValueError": 1}   # where the error was raised: only in full
    assert "pkg.m:unrelated" in g["outside"]["functions"]
    assert a["calls_focus"] == a["calls_full"] == 4 and a["same_all"] == 4
    assert out["focus_functions_never_recorded"] == []

    from desa.tracer_check import ff_line
    line = ff_line(out)
    assert "below them" in line and "same args 4" in line
    assert "skipped" in ff_line({"skipped": "pytracer_full: no trace (timed out)"})
