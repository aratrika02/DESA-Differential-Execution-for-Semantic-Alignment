"""tracer.py run directly (no executor, no LLM): naming, import phase, exceptions, exit code."""
import json
import subprocess
import sys
from pathlib import Path

TRACER = Path(__file__).resolve().parents[1] / "sandbox_tools" / "tracer.py"


def run(repo: Path, script: str, *extra):
    (repo / "run_me.py").write_text(script)
    out = repo.parent / "trace.jsonl"
    p = subprocess.run([sys.executable, str(TRACER), "--mode", "function", "--root", str(repo), "--out", str(out),
                        *extra, "--script", str(repo / "run_me.py")], cwd=repo, capture_output=True, text=True)
    line = [l for l in p.stdout.splitlines() if l.startswith("TRACE_SUMMARY:")][-1]
    events = [json.loads(l) for l in out.read_text().splitlines()]
    return json.loads(line[len("TRACE_SUMMARY:"):]), events


def make(tmp_path):
    r = tmp_path / "repo"
    for d in ("a", "b"):
        (r / d).mkdir(parents=True, exist_ok=True)
        (r / d / "__init__.py").write_text("")          # identical empty modules in two files
    (r / "a" / "base.py").write_text(
        "import functools\n"
        "def deco(f):\n"
        "    @functools.wraps(f)\n"
        "    def wrapper(*a, **k):\n"
        "        return f(*a, **k)\n"
        "    return wrapper\n\n"
        "class Lazy:\n"
        "    def __init__(self, f):\n"
        "        self.f = f\n"
        "    def __get__(self, obj, owner):\n"
        "        return self.f(obj)\n\n"
        "class Base:\n"
        "    def __init__(self):\n"
        "        self.x = 1\n"
        "    def inherited(self):\n"
        "        return self.__private()\n"
        "    def __private(self):\n"
        "        return 2\n"
        "    def overridden(self):\n"
        "        return 3\n"
        "    @property\n"
        "    def prop(self):\n"
        "        return 4\n"
        "    @classmethod\n"
        "    def make(cls):\n"
        "        return cls()\n"
        "    @deco\n"
        "    def decorated(self):\n"
        "        return 5\n"
        "    @Lazy\n"
        "    def lazy(self):\n"
        "        return 6\n\n"
        "def at_import():\n"
        "    return 0\n\n"
        "VALUE = at_import()\n")
    (r / "b" / "sub.py").write_text(
        "from a.base import Base\n\n"
        "class Sub(Base):\n"
        "    def overridden(self):\n"
        "        return 30\n")
    return r


SCRIPT = ("from b.sub import Sub\n"
          "s = Sub.make()\n"
          "s.inherited(); s.overridden(); s.prop; s.decorated(); s.lazy\n"
          "from a.base import at_import\n"
          "at_import()\n"
          "try:\n"
          "    int('x')\n"
          "except ValueError:\n"
          "    pass\n")


def names(summary, key="functions_called_in_order"):
    return {k: n for k, n in summary[key]}


def test_defining_class_names(tmp_path):
    s, _ = run(make(tmp_path), SCRIPT)
    f = names(s)
    assert f["a/base.py::Base.__init__"] == 1             # not Sub.__init__
    assert f["a/base.py::Base.inherited"] == 1
    assert f["a/base.py::Base.__private"] == 1            # mangled name found
    assert f["b/sub.py::Sub.overridden"] == 1
    assert f["a/base.py::Base.prop"] == 1                 # property getter
    assert f["a/base.py::Base.make"] == 1                 # classmethod
    assert f["a/base.py::Base.decorated"] == 1            # behind functools.wraps
    assert f["a/base.py::Base.lazy"] == 1                 # descriptor holding the function
    assert not [k for k in f if "Sub." in k and "overridden" not in k]


def test_identical_code_in_two_files_not_merged(tmp_path):
    s, _ = run(make(tmp_path), SCRIPT)
    imp = names(s, "functions_called_during_imports")
    assert imp["a/__init__.py::<module>"] == 1 and imp["b/__init__.py::<module>"] == 1


def test_import_phase_split(tmp_path):
    s, ev = run(make(tmp_path), SCRIPT)
    f, imp = names(s), names(s, "functions_called_during_imports")
    assert imp["a/base.py::at_import"] == 1 and f["a/base.py::at_import"] == 1   # one call each phase
    assert "a/base.py::<module>" in imp and "a/base.py::Base" in imp            # module and class bodies
    assert [k for k in f if k.endswith("<module>")] == ["run_me.py::<module>"]   # only the program itself
    assert not [e for e in ev if e.get("phase") == "import"]                  # not written by default
    s2, ev2 = run(make(tmp_path), SCRIPT, "--import-events")
    assert [e for e in ev2 if e.get("phase") == "import"]
    assert names(s2) == f


def test_exit_code_and_caught_exception(tmp_path):
    s, ev = run(make(tmp_path), SCRIPT)
    assert s["status"] == "completed" and s["exit_code"] == 0 and s["uncaught_exception"] is None
    s, ev = run(make(tmp_path), "from a.base import Base\nBase().missing()\n")
    assert s["status"] == "exception" and s["exit_code"] is None
    assert s["uncaught_exception"]["type"] == "AttributeError"
