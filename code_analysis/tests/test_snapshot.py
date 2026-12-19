"""--snapshot (and the default safe values) must never run code of the traced program's objects.
Trap objects count every hook a careless recorder could trigger; all counts must stay 0."""
import json
import subprocess
import sys
from pathlib import Path

TRACER = Path(__file__).resolve().parents[1] / "sandbox_tools" / "tracer.py"

TRAPS = r'''
CALLS = {}
def hit(name):
    CALLS[name] = CALLS.get(name, 0) + 1

class Trap(object):
    def __init__(self):
        object.__setattr__(self, "x", 1)
        object.__setattr__(self, "name", "trap")
        object.__setattr__(self, "items_", [1, 2])
    def __getattribute__(self, n):
        if n not in ("__class__", "__dict__"):
            hit("getattribute:" + n)
        return object.__getattribute__(self, n)
    def __getattr__(self, n): hit("getattr:" + n); raise AttributeError(n)
    def __repr__(self): hit("repr"); return "Trap()"
    def __str__(self): hit("str"); return "Trap"
    def __eq__(self, o): hit("eq"); return False
    def __hash__(self): hit("hash"); return 1
    def __len__(self): hit("len"); return 0
    def __iter__(self): hit("iter"); return iter(())
    def __bool__(self): hit("bool"); return True
    def __reduce_ex__(self, p): hit("reduce"); raise TypeError
    def __getstate__(self): hit("getstate"); return {}
    def __dir__(self): hit("dir"); return []
    @property
    def prop(self): hit("property"); return 42

class SlotTrap(object):
    __slots__ = ("a", "__b", "unset")
    def __init__(self): self.a = 1; self.__b = "two"
    @property
    def p(self): hit("slot_property"); return 0
    def __repr__(self): hit("slot_repr"); return "S"

EMPTY = object()
class Lazy(object):                      # like django.utils.functional.LazyObject
    def __init__(self, f): self.__dict__["_setupfunc"] = f; self.__dict__["_wrapped"] = EMPTY
    def _setup(self): hit("lazy_setup"); self.__dict__["_wrapped"] = self._setupfunc()
    def __getattr__(self, n):
        if self._wrapped is EMPTY: self._setup()
        return getattr(self._wrapped, n)
    @property
    def __class__(self):
        hit("lazy___class__"); self._setup(); return type(self._wrapped)
    def __repr__(self): hit("lazy_repr"); return "Lazy"

class EvilDict(dict):
    def items(self): hit("dict_items"); return []
    def keys(self): hit("dict_keys"); return []
    def __iter__(self): hit("dict_iter"); return iter(())
    def __len__(self): hit("dict_len"); return 0
    def __getitem__(self, k): hit("dict_getitem"); return None

class EvilList(list):
    def __iter__(self): hit("list_iter"); return iter(())
    def __len__(self): hit("list_len"); return 0
    def __getitem__(self, i): hit("list_getitem"); return None

class DictProp(object):
    @property
    def __dict__(self): hit("dict_property"); return {"fake": 1}

class MyStr(str):
    def __str__(self): hit("mystr_str"); return "x"
    def __repr__(self): hit("mystr_repr"); return "x"

def use(trap, slot, lazy, ed, el, dp, s, nested):
    return trap
'''

SCRIPT = r'''
import json
from pkg.traps import *
t = Trap()
n = {"inner": [Trap(), {"deep": Lazy(lambda: 5)}]}
r = use(t, SlotTrap(), Lazy(lambda: 3), EvilDict(k=1, j=2), EvilList([1, 2, 3]), DictProp(), MyStr("hello"), n)
print("CALLS:" + json.dumps(CALLS))
'''


def run(tmp_path, *extra):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "traps.py").write_text(TRAPS)
    (repo / "run.py").write_text(SCRIPT)
    out = tmp_path / "t.jsonl"
    p = subprocess.run([sys.executable, str(TRACER), "--mode", "function", "--root", str(repo), "--out", str(out),
                        *extra, "--script", str(repo / "run.py")], cwd=repo, capture_output=True, text=True)
    calls = json.loads([l for l in p.stdout.splitlines() if l.startswith("CALLS:")][-1][6:])
    events = [json.loads(l) for l in out.read_text().splitlines()]
    call = [e for e in events if e.get("ev") == "call" and e["fn"].endswith("::use")][0]
    ret = [e for e in events if e.get("ev") == "return" and e["fn"].endswith("::use")][0]
    return calls, call["args"], ret["value"]


def test_default_values_run_no_object_code(tmp_path):
    calls, args, _ = run(tmp_path)
    assert calls == {}, calls                         # incl. no lazy___class__ / lazy_setup (the isinstance fix)
    assert args["trap"].startswith("<Trap at 0x") and args["lazy"].startswith("<Lazy at 0x")


def test_snapshot_runs_no_object_code_and_shows_fields(tmp_path):
    calls, a, ret = run(tmp_path, "--snapshot", "--snapshot-depth", "3")
    assert calls == {}, calls
    assert a["trap"]["@type"] == "Trap" and a["trap"]["x"] == 1 and a["trap"]["name"] == "trap"
    assert a["trap"]["items_"] == [1, 2] and "prop" not in a["trap"]
    assert a["slot"]["a"] == 1 and a["slot"]["__b"] == "two" and a["slot"]["unset"] == "@unset"
    assert a["lazy"]["@type"] == "Lazy" and a["lazy"]["_wrapped"]["@type"] == "object"     # still unevaluated
    assert a["ed"] == {"k": 1, "j": 2} and a["el"] == [1, 2, 3]       # real storage, not the overrides
    assert set(a["dp"]) == {"@type", "@id"}                            # fake __dict__ property not read
    assert a["s"] == {"@type": "MyStr", "value": "hello"}
    deep = a["nested"]["inner"]
    assert deep[0]["@type"] == "Trap" and deep[1]["deep"]["@type"] == "Lazy"
    assert ret["@id"] == a["trap"]["@id"] and ret["x"] == 1             # same object: same label, re-recorded


def test_snapshot_limits(tmp_path):
    calls, a, _ = run(tmp_path, "--snapshot", "--snapshot-depth", "1", "--snapshot-items", "1")
    assert calls == {}, calls
    assert a["nested"] == {"inner": {"@type": "list", "@len": 2}}
    assert a["el"][-1] == {"@more": 2} and len(a["el"]) == 2
    assert "@more" in a["trap"]


def test_snapshot_only_named_functions(tmp_path):
    calls, a, _ = run(tmp_path, "--snapshot", "--snapshot-functions", "other_function")
    assert calls == {} and a["trap"].startswith("<Trap at 0x")


def test_snapshot_numpy_arrays(tmp_path):
    import pytest
    np = pytest.importorskip("numpy")
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "m.py").write_text("def f(a, b, c):\n    return a\n")
    (repo / "run.py").write_text("import numpy as np\nfrom pkg.m import f\n"
                                 "f(np.arange(3), np.zeros((50, 2)), np.int64(7))\n")
    out = tmp_path / "t.jsonl"
    subprocess.run([sys.executable, str(TRACER), "--mode", "function", "--root", str(repo), "--out", str(out),
                    "--snapshot", "--script", str(repo / "run.py")], cwd=repo, check=True, capture_output=True)
    call = [json.loads(l) for l in out.read_text().splitlines() if '"ev": "call"' in l and "::f" in l][0]
    a, b, c = call["args"]["a"], call["args"]["b"], call["args"]["c"]
    assert a["@type"] == "ndarray" and a["shape"] == [3] and a["values"] == [0, 1, 2] and a["dtype"].startswith("int")
    assert b["shape"] == [50, 2] and b["size"] == 100 and "values" not in b      # large: shape and dtype only
    assert c["@type"] == "int64" and c["values"] == 7
