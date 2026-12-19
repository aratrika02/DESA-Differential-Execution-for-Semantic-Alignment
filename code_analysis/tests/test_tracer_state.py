"""State before / after (args_changed), state between call and return (--state-functions) and data-flow links
(--dataflow) in the tracer; plus the trap objects with these options on (no object code may run)."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_snapshot as ts  # noqa: E402  (same folder: the trap objects)

TRACER = Path(__file__).resolve().parents[1] / "sandbox_tools" / "tracer.py"

M = '''class Box(object):
    def __init__(self):
        self.x = 0

def mutate(box, lst, n):
    box.x = 5
    lst.append(n)
    return None

def rebind(lst):
    lst = [9]
    return lst

def g(a, b):
    c = a + 1
    d = [c]
    d.append(b)
    e = c * 2
    return e + len(d)

def caller():
    return g(1, 2)

def last(a):
    z = a * 3
'''
SCRIPT = "from pkg.m import *\nmutate(Box(), [1], 2)\nrebind([1])\ncaller()\nlast(1)\n"


def trace(tmp_path, *extra, mode="function"):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "m.py").write_text(M)
    (repo / "run.py").write_text(SCRIPT)
    out = tmp_path / "t.jsonl"
    p = subprocess.run([sys.executable, str(TRACER), "--mode", mode, "--root", str(repo), "--out", str(out),
                        *extra, "--script", str(repo / "run.py")], cwd=repo, capture_output=True, text=True)
    assert "TRACE_SUMMARY:" in p.stdout, p.stdout + p.stderr
    summ = json.loads(p.stdout.split("TRACE_SUMMARY:")[-1])
    assert summ["status"] == "completed", summ
    return [json.loads(l) for l in out.read_text().splitlines()]


def ev(events, kind, fn, line=None):
    return [e for e in events if e["ev"] == kind and e["fn"].endswith("::" + fn) and (line is None or e["line"] == line)]


def test_args_changed_default_and_snapshot(tmp_path):
    e = trace(tmp_path)
    r = ev(e, "return", "mutate")[0]
    assert r["args_changed"] == {"lst": "[1, 2]"}           # list content visible; Box only as <Box at 0x..>
    assert "args_changed" not in ev(e, "return", "rebind")[0]   # rebinding the name is not a change
    e = trace(tmp_path, "--snapshot")
    r = ev(e, "return", "mutate")[0]
    assert r["args_changed"]["box"]["x"] == 5 and r["args_changed"]["lst"] == [1, 2]
    c = ev(e, "call", "mutate")[0]
    assert c["args"]["box"]["x"] == 0 and c["args"]["box"]["@id"] == r["args_changed"]["box"]["@id"]
    assert "args_changed" not in ev(trace(tmp_path, "--no-after"), "return", "mutate")[0]


def test_state_functions_function_mode(tmp_path):
    e = trace(tmp_path, "--state-functions", "g")
    lines = ev(e, "line", "g")
    assert [l["line"] for l in lines] == [15, 16, 17, 18, 19]
    assert not ev(e, "line", "mutate") and ev(e, "call", "caller")    # other functions: calls only
    assert lines[0]["changed"] == {"a": "1", "b": "2"}              # before line 15 runs
    assert lines[1]["changed"] == {"c": "2"}
    assert lines[3]["changed"] == {"d": "[2, 2]"}                     # in-place append seen at the next line
    assert lines[4]["changed"] == {"e": "4"}
    assert "changed" not in ev(e, "return", "g")[0] and ev(e, "return", "g")[0]["value"] == "6"
    e = trace(tmp_path, "--state-functions", "last")
    assert ev(e, "return", "last")[0]["changed"] == {"z": "3"}       # set by the last line: only at return


def test_dataflow_links(tmp_path):
    e = trace(tmp_path, "--state-functions", "g", "--dataflow")
    call = ev(e, "call", "g")[0]
    L = dict((l["line"], l) for l in ev(e, "line", "g"))
    assert L[15]["uses"] == {"a": call["id"]}                          # parameter: from the call
    assert L[16]["assigned"] == {"c": L[15]["id"]} and L[16]["uses"] == {"c": L[15]["id"]}
    assert L[17]["uses"] == {"d": L[16]["id"], "b": call["id"]}
    assert L[18]["assigned"] == {"d": L[17]["id"]}                     # changed in place by d.append(b)
    assert L[18]["uses"] == {"c": L[15]["id"]}
    assert L[19]["uses"] == {"e": L[18]["id"], "d": L[17]["id"]}
    assert L[19]["assigned"] == {"e": L[18]["id"]} and "assigned" not in ev(e, "return", "g")[0]
    e = trace(tmp_path, "--state-functions", "last", "--dataflow")
    assert ev(e, "return", "last")[0]["assigned"] == {"z": ev(e, "line", "last")[-1]["id"]}
    out = subprocess.run([sys.executable, str(TRACER), "--mode", "function", "--dataflow", "--out",
                          str(tmp_path / "x.jsonl"), "--script", "x.py"], capture_output=True, text=True)
    assert "needs line events" in out.stdout


def test_variable_mode_final_and_dataflow(tmp_path):
    e = trace(tmp_path, "--functions", "g,last", "--watch", "c,e,z", "--dataflow", mode="variable")
    assert ev(e, "return", "last")[0]["changed"] == {"z": "3"}        # after the last line ran
    L = dict((l["line"], l) for l in ev(e, "line", "g"))
    assert L[16]["changed"] == {"c": "2"} and "d" not in json.dumps(L[17].get("changed", {}))
    assert L[18]["uses"] == {"c": L[15]["id"]}


def test_line_names():
    sys.path.insert(0, str(TRACER.parent))
    from tracer import line_names
    assert line_names("c = a + b") == ["a", "b"]
    assert line_names("x += y") == ["x", "y"]
    assert line_names("d[k] = f(v, key=w)") == ["d", "k", "f", "v", "w"]
    assert line_names("for i, x in enumerate(xs):") == ["enumerate", "xs"]
    assert line_names("with open(p) as fh:") == ["open", "p"]
    assert line_names("return self.cache.get(name)") == ["self", "name"]
    assert line_names("if (a and") == ["a"]                             # multi-line statement: first line only


def test_traps_with_state_and_dataflow(tmp_path):
    calls, a, _ = ts.run(tmp_path, "--snapshot", "--state-functions", "use", "--dataflow")
    assert calls == {}, calls
    calls, a, _ = ts.run(tmp_path, "--state-functions", "use", "--dataflow")
    assert calls == {}, calls


def test_traps_variable_mode(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "traps.py").write_text(ts.TRAPS)
    (repo / "run.py").write_text(ts.SCRIPT)
    for extra in ([], ["--snapshot"]):
        p = subprocess.run([sys.executable, str(TRACER), "--mode", "variable", "--functions", "use", "--watch",
                            "trap,lazy,ed,el,dp,s,nested", "--dataflow", "--root", str(repo), "--out",
                            str(tmp_path / "t.jsonl"), *extra, "--script", str(repo / "run.py")],
                           cwd=repo, capture_output=True, text=True)
        calls = json.loads([l for l in p.stdout.splitlines() if l.startswith("CALLS:")][-1][6:])
        assert calls == {}, (extra, calls)
