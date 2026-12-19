import json
from pathlib import Path

from intent.linked import NAME_BASED_BODY_LIMIT, build_linked_code


def _spans(root: Path, rel: str) -> dict:
    """qname -> spans for every def/class in one file (enough for these tests)."""
    import ast
    module = rel[:-3].replace("/", ".")
    spans = {}

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                q = f"{prefix}.{child.name}"
                spans.setdefault(q, []).append({"span": {
                    "file": rel, "start_line": child.lineno, "end_line": child.end_lineno}})
                visit(child, q)
    visit(ast.parse((root / rel).read_text()), module)
    return spans


def _repo(tmp_path: Path) -> Path:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "m.py").write_text(
        "class Helper:\n"
        "    pass\n"
        "\n"
        "class Q:\n"
        "    def set_vals(self):\n"
        "        self.vals = (1,)\n"
        "\n"
        "    @property\n"
        "    def out(self):\n"
        "        return Helper if self.vals else None\n"
        "\n"
        "def reader(q):\n"
        "    return q.out\n"
        "\n"
        "def caller():\n"
        "    return reader(Q())\n"
    )
    return tmp_path


def _change(root, spans, qname, before):
    span = spans[qname][0]["span"]
    lines = (root / span["file"]).read_text().splitlines()
    after = "\n".join(lines[span["start_line"] - 1: span["end_line"]])
    return {"subject": qname,
            "before_definitions": [{"file": span["file"], "source": before}],
            "after_definitions": [{"file": span["file"], "source": after}]}


def test_linked_code_finds_referenced_writer_and_property_user(tmp_path):
    root = _repo(tmp_path)
    spans = _spans(root, "pkg/m.py")
    stage0 = {
        "edited_symbols": [{"qname": "pkg.m.Q.out", "file": "pkg/m.py",
                            "definition_role": "property_getter"}],
        "downstream_dependencies": [],
        "affected_symbols": [{"qname": "pkg.m.caller", "relation": "caller",
                              "role": "production_source", "connected_to": "pkg.m.Q.out"}],
    }
    change = _change(root, spans, "pkg.m.Q.out", "def out(self):\n    return None\n")
    section = build_linked_code(stage0, [change], spans, root)

    links = {(b["link"], b["qname"]) for b in section["bodies"]}
    assert ("referenced", "pkg.m.Helper") in links          # newly named class
    assert ("attr_writer", "pkg.m.Q.set_vals") in links     # sets .vals, newly read
    assert ("property_user", "pkg.m.reader") in links       # reads .out
    assert ("caller", "pkg.m.caller") in links
    assert all(b["qname"] != "pkg.m.Q.out" for b in section["bodies"])  # edit not repeated
    order = [b["link"] for b in section["bodies"]]
    assert order == sorted(order, key=["callee", "referenced", "attr_writer",
                                       "property_user", "caller"].index)


def test_common_names_become_names_only(tmp_path):
    root = _repo(tmp_path)
    extra = "".join(f"\ndef r{i}(q):\n    return q.out\n" for i in range(NAME_BASED_BODY_LIMIT + 1))
    (root / "pkg" / "m.py").write_text((root / "pkg" / "m.py").read_text() + extra)
    spans = _spans(root, "pkg/m.py")
    stage0 = {"edited_symbols": [{"qname": "pkg.m.Q.out", "file": "pkg/m.py",
                                  "definition_role": "property_getter"}]}
    change = _change(root, spans, "pkg.m.Q.out", "def out(self):\n    return None\n")
    section = build_linked_code(stage0, [change], spans, root)
    users = [n for n in section["names_only"] if n["link"] == "property_user"]
    assert len(users) == NAME_BASED_BODY_LIMIT + 2
    assert all(n["matching_line"] == "return q.out" for n in users)
    assert not any(b["link"] == "property_user" for b in section["bodies"])


def test_without_stage0_section_keeps_shape():
    section = build_linked_code({}, [], {}, Path("."))
    assert section["bodies"] == [] and section["names_only"] == []
    assert section["status"] == "not_available_without_stage0"
