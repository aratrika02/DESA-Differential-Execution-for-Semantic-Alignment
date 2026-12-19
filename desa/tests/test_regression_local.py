"""Offline tests of desa/regression.py helpers (no sandbox, no LLM)."""
from desa.regression import (choose_tests, failure_text, mirror_files, outside_functions, parse_results, search_names,
                             source_only, targets)

RCFG = {"max_name_files": 3, "max_files_per_name": 2, "max_test_modules": 3}


def test_outside_functions_matching():
    loc = {"a/b.py::C.m", "a/b.py::f"}
    changed = {"a/b.py::C.m", "a/b.py::C", "a/b.py::C.m.inner", "a/b.py::g", "tests/test_b.py::test_x", "a/c.py::D.n"}
    assert outside_functions(changed, loc) == ["a/b.py::g", "a/c.py::D.n"]


def test_source_only_drops_test_files():
    p = ("diff --git a/pkg/x.py b/pkg/x.py\n--- a/pkg/x.py\n+++ b/pkg/x.py\n@@ -1 +1 @@\n-a\n+b\n"
         "diff --git a/tests/test_x.py b/tests/test_x.py\n--- a/tests/test_x.py\n+++ b/tests/test_x.py\n@@ -1 +1 @@\n-a\n+b\n")
    src, dropped = source_only(p)
    assert "pkg/x.py" in src and "tests/test_x.py" not in src and dropped == ["tests/test_x.py"]


def test_search_names_and_choice():
    names = search_names(["a.py::C.__init__", "a.py::C.resolve", "a.py::get"])
    assert names == [("a.py::C.__init__", "C", None), ("a.py::C.resolve", "resolve", "C"), ("a.py::get", "get", None)]
    counts = {"C": {"tests/test_1.py": 2, "tests/models.py": 9},
              "resolve": {f"tests/test_{i}.py": i for i in range(5)},
              "get": {"tests/test_9.py": 1}}
    files, notes = choose_tests(counts, names, RCFG)
    assert files == ["tests/test_1.py", "tests/test_9.py"]       # models.py is not a test module; resolve falls back to C
    assert "too common" not in notes["a.py::C.resolve"] and "'C'" in notes["a.py::C.resolve"]


def test_mirror_and_exclude():
    allf = ["xarray/tests/test_merge.py", "xarray/tests/test_computation.py", "tests/test_directive_code.py",
            "tests/gis_tests/test_merge.py", "tests/test_code_block.py"]
    assert mirror_files("xarray/core/merge.py::f", allf) == ["tests/gis_tests/test_merge.py", "xarray/tests/test_merge.py"]
    assert mirror_files("sphinx/directives/code.py::R.m", allf) == ["tests/test_directive_code.py"]
    cfg = dict(RCFG, exclude_tests=["tests/gis_tests/"])
    files, _ = choose_tests({}, [("xarray/core/merge.py::f", "fname", None)], cfg, allf)
    assert files == ["xarray/tests/test_merge.py"]


def test_targets_django_and_pytest():
    assert targets("django", ["tests/model_fields/test_uuid.py", "tests/queries/tests.py"], "tests") == \
        ["model_fields.test_uuid", "queries.tests"]
    assert targets("xarray", ["xarray/tests/test_x.py"], "xarray/tests") == ["xarray/tests/test_x.py"]


DJ = """test_a (app.tests.T) ... ok
test_b (app.tests.T.test_b) ... FAIL
test_c (app.tests.T)
Docstring of c ... ok
test_d (app.tests.T) ... skipped 'x'
test_e (app.tests.T) ... ERROR

======================================================================
FAIL: test_b (app.tests.T.test_b)
----------------------------------------------------------------------
Traceback (most recent call last):
AssertionError: 1 != 2

======================================================================
ERROR: test_e (app.tests.T)
----------------------------------------------------------------------
Traceback (most recent call last):
ValueError: boom

----------------------------------------------------------------------
Ran 5 tests in 0.1s
"""

PY = """____________________ test_two ____________________
    assert 1 == 2
E   AssertionError
=========================== short test summary info ============================
PASSED xarray/tests/test_x.py::test_one
FAILED xarray/tests/test_x.py::test_two - AssertionError
SKIPPED [1] xarray/tests/test_x.py:10: no dask
ERROR xarray/tests/test_x.py::test_three
"""


def test_parse_django():
    r = parse_results("django", DJ)
    assert r == {"app.tests.T.test_a": "pass", "app.tests.T.test_b": "fail", "app.tests.T.test_c": "pass",
                 "app.tests.T.test_d": "skip", "app.tests.T.test_e": "fail"}
    assert "1 != 2" in failure_text("django", DJ, "app.tests.T.test_b")
    assert "boom" in failure_text("django", DJ, "app.tests.T.test_e")


def test_parse_pytest():
    r = parse_results("xarray", PY)
    assert r["xarray/tests/test_x.py::test_one"] == "pass"
    assert r["xarray/tests/test_x.py::test_two"] == "fail" and r["xarray/tests/test_x.py::test_three"] == "fail"
    assert "AssertionError" in failure_text("xarray", PY, "xarray/tests/test_x.py::test_two")
