"""Hint builder on a real trace of a reproduction script (local repository, no Modal)."""
from code_analysis.executor import LocalExecutor
from code_analysis.tests.test_tools_local import make_repo
from reproduction.hints import build
from reproduction.sandbox_tools.hint_builder import words, split_key

SCRIPT = ("from pkg.core import Box\n"
          "print(Box(2).double())\n"
          "try:\n    Box(6).double()\nexcept ValueError as e:\n    print(e)\n    print('BUG_REPRODUCED')\n")


def test_hints_from_trace(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / "pkg" / "other.py").write_text("def unrelated_helper():\n    return 'cache warmup'\n")
    (repo / "pkg" / "__init__.py").write_text("from pkg.other import unrelated_helper\nunrelated_helper()\n")
    ex = LocalExecutor(str(repo), str(tmp_path / "scratch"))
    ex.install_tools()
    issue = "Box.double() raises ValueError for 6: helper refuses values over ten. Expected 13."
    res = build(ex, SCRIPT, issue, k=10, timeout=60)
    keys = [h["trace_key"] for h in res["hints"]]
    srcs = [h["source"] for h in res["hints"]]
    assert res["trace_summary"]["status"] == "completed" and res["marker_in_traced_run"]
    assert res["notes"]["exception_chain"]["type"] == "ValueError"
    assert keys[:2] == ["pkg/core.py::helper", "pkg/core.py::Box.double"] and srcs[:2] == ["exception_chain"] * 2
    assert "pkg/other.py::unrelated_helper" not in keys            # called only during import
    h = res["hints"][1]
    assert (h["keyword"], h["class_name"], h["file_path"]) == ("double", "Box", "pkg/core.py")
    assert "pkg/core.py::Box.__init__" in keys and srcs[keys.index("pkg/core.py::Box.__init__")] == "bm25"


def test_no_exception_in_issue_uses_names_and_bm25(tmp_path):
    repo = make_repo(tmp_path / "repo")
    ex = LocalExecutor(str(repo), str(tmp_path / "scratch"))
    ex.install_tools()
    res = build(ex, "from pkg.core import Box\nprint(Box(2).double())\nprint('BUG_REPRODUCED')\n",
                "Box.double returns the wrong value: it doubles and adds one", k=1, timeout=60)
    assert "exception_chain" not in res["notes"]
    assert [h["source"] for h in res["hints"]] == ["issue_name"] and res["hints"][0]["keyword"] == "double"


def test_helpers():
    assert words("references_column getPrepValue XMLParser") == ["references", "column", "get", "prep", "value", "xml", "parser"]
    assert split_key("a/b.py::Outer.Inner.m") == ("a/b.py", "Outer.Inner", "m") and split_key("a.py::f") == ("a.py", "", "f")
