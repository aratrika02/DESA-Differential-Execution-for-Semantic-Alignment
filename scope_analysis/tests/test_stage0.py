from __future__ import annotations

import subprocess
import shutil
from pathlib import Path

from input.models import Profile
from scope_analysis import cli as scope_cli
from scope_analysis.stage0 import build_arm, classify_file, git_file_changes
from static_analysis.changes import compare_definitions, seed_facts
from static_analysis.cli import _exact_seed_spans
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.factset import FactSet


PROFILE = Profile(
    repo="example/repo",
    package_roots=["pkg"],
    hash_extensions=[".py"],
    skip_dirs=["tests", "docs"],
)


def extract(root: Path) -> FactSet:
    return FactSet(LibCSTExtractor().run(root, PROFILE).facts)


def tree(root: Path, source: str) -> Path:
    package = root / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "model.py").write_text(source, encoding="utf-8")
    return root


def test_class_body_and_method_are_independent_edit_sites(tmp_path):
    base = tree(tmp_path / "base", "class C:\n    flag = False\n    def f(self):\n        return 1\n")
    arm = tree(tmp_path / "arm", "class C:\n    flag = True\n    def f(self):\n        return 2\n")

    changes = compare_definitions(extract(base), extract(arm))
    found = {(change.qname, change.facets) for change in changes}

    assert ("pkg.model.C", ("class_body",)) in found
    assert ("pkg.model.C.f", ("body",)) in found


def test_method_only_edit_does_not_mark_class(tmp_path):
    base = tree(tmp_path / "base", "class C:\n    flag = False\n    def f(self):\n        return 1\n")
    arm = tree(tmp_path / "arm", "class C:\n    flag = False\n    def f(self):\n        return 2\n")

    assert [change.qname for change in compare_definitions(extract(base), extract(arm))] == [
        "pkg.model.C.f"
    ]


def test_getter_and_setter_have_distinct_stable_identities(tmp_path):
    source = """class C:
    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new):
        self._value = new
"""
    arm_source = source.replace("self._value = new", "self._value = int(new)")
    base = extract(tree(tmp_path / "base", source))
    arm = extract(tree(tmp_path / "arm", arm_source))

    definitions = [fact for fact in base if fact.subject.qname == "pkg.model.C.value"]
    assert {fact.attrs["definition_role"] for fact in definitions} == {
        "property_getter", "property_setter"
    }
    [change] = compare_definitions(base, arm)
    assert change.key.role == "property_setter"
    assert change.facets == ("body",)
    exact = _exact_seed_spans(seed_facts([change], "arm"), arm)
    assert len(exact) == 1
    # Seed starts at the @value.setter decorator (line 6), never reaching the
    # getter (lines 2-4).
    assert exact[0][1:] == (6, 8)


def test_duplicate_conditional_definitions_use_occurrences(tmp_path):
    source = """if USE_A:
    def process():
        return 1
else:
    def process():
        return 2
"""
    facts = extract(tree(tmp_path / "tree", source))
    definitions = [fact for fact in facts if fact.subject.qname == "pkg.model.process"]
    assert [fact.attrs["definition_occurrence"] for fact in definitions] == ["0", "1"]


def test_inserting_duplicate_definition_does_not_make_existing_ones_change(tmp_path):
    base_source = """if A:
    def process(): return 1
else:
    def process(): return 2
"""
    arm_source = """if NEW:
    def process(): return 0
if A:
    def process(): return 1
else:
    def process(): return 2
"""
    base = extract(tree(tmp_path / "base", base_source))
    arm = extract(tree(tmp_path / "arm", arm_source))
    changes = [change for change in compare_definitions(base, arm)
               if change.qname == "pkg.model.process"]
    assert len(changes) == 1
    assert changes[0].change == "added"


def test_signature_decorator_and_base_changes_are_seeds(tmp_path):
    base_source = """class Base: pass
class C(Base):
    def f(self, value=False):
        return value
"""
    arm_source = """class Base: pass
class Mixin: pass
class C(Mixin, Base):
    @classmethod
    def f(cls, value=True) -> bool:
        return value
"""
    base = extract(tree(tmp_path / "base", base_source))
    arm = extract(tree(tmp_path / "arm", arm_source))
    changes = compare_definitions(base, arm)
    by_name = {change.qname: change for change in changes}

    assert "class_header" in by_name["pkg.model.C"].facets
    # Changing method role is represented explicitly as removal + addition;
    # both sides still receive exact seeds.
    f_changes = [change for change in changes if change.qname == "pkg.model.C.f"]
    assert {change.change for change in f_changes} == {"added", "removed"}
    assert {fact.subject.qname for fact in seed_facts(changes, "base")} >= {
        "pkg.model.C", "pkg.model.C.f"
    }
    assert {fact.subject.qname for fact in seed_facts(changes, "arm")} >= {
        "pkg.model.C", "pkg.model.C.f"
    }


def test_documentation_only_is_not_behavioral_edit(tmp_path):
    base = extract(tree(tmp_path / "base", 'def f():\n    """Old."""\n    return 1\n'))
    arm = extract(tree(tmp_path / "arm", 'def f():\n    """New."""\n    return 1\n'))
    [change] = compare_definitions(base, arm)
    assert change.change == "documentation_only"
    assert seed_facts([change], "base") == []
    assert seed_facts([change], "arm") == []


def test_comment_only_and_formatting_only_are_distinct(tmp_path):
    source = "def f():\n    return 1\n"
    commented = "def f():\n    # explanation\n    return 1\n"
    formatted = "def f():\n    return  1\n"
    base = extract(tree(tmp_path / "base", source))
    comment_arm = extract(tree(tmp_path / "comment", commented))
    format_arm = extract(tree(tmp_path / "format", formatted))

    [comment_change] = compare_definitions(base, comment_arm)
    [format_change] = compare_definitions(base, format_arm)
    assert comment_change.change == "documentation_only"
    assert comment_change.facets == ("documentation",)
    assert format_change.change == "formatting_only"
    assert format_change.facets == ("formatting",)
    assert seed_facts([format_change], "arm") == []


def test_standard_text_configuration_is_not_documentation():
    assert classify_file("requirements.txt")[0] == "configuration_or_build"
    assert classify_file("requirements-dev.txt")[0] == "configuration_or_build"
    assert classify_file("docs/requirements.txt")[0] == "configuration_or_build"


def test_full_git_inventory_keeps_skipped_and_non_python_files(tmp_path):
    base = tmp_path / "repo"
    base.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=base, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=base, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=base, check=True)
    tree(base, "def f():\n    return 1\n")
    (base / "tests").mkdir()
    (base / "tests" / "test_model.py").write_text("def test_x(): pass\n")
    (base / "docs").mkdir()
    (base / "docs" / "guide.rst").write_text("Old\n")
    (base / "pyproject.toml").write_text("[build-system]\n")
    subprocess.run(["git", "add", "."], cwd=base, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=base, check=True)

    (base / "pkg" / "model.py").write_text("def f():\n    return 2\n")
    (base / "tests" / "test_model.py").write_text("def test_x(): assert True\n")
    (base / "docs" / "guide.rst").write_text("New\n")
    (base / "pyproject.toml").write_text("[build-system]\nrequires=[]\n")
    (base / "reproduce.py").write_text("assert True\n")

    records = git_file_changes(base, base, PROFILE)
    by_path = {item["path"]: item for item in records}
    assert set(by_path) == {
        "docs/guide.rst", "pkg/model.py", "pyproject.toml", "reproduce.py",
        "tests/test_model.py",
    }
    assert by_path["tests/test_model.py"]["role"] == "test"
    assert not by_path["tests/test_model.py"]["structurally_analysed"]
    assert by_path["reproduce.py"]["role"] == "reproduction_scenario"


def test_stage0_categories_are_separate(tmp_path):
    base_source = """def changed():
    return 1

def documented():
    \"\"\"Old.\"\"\"
    return 2
"""
    arm_source = base_source.replace("return 1", "return 3").replace("Old.", "New.")
    base_root = tree(tmp_path / "base", base_source)
    arm_root = tree(tmp_path / "arm", arm_source)
    # build_arm's Git inventory is exercised above; use empty repositories here
    # by monkey-like setup with one committed base copied into the arm.
    for root in (base_root, arm_root):
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "snapshot"], cwd=root, check=True)
    payload = build_arm(
        instance_id="example-1", arm="candidate", base_root=base_root,
        arm_root=arm_root, base_facts=extract(base_root), arm_facts=extract(arm_root),
        profile=PROFILE,
    )
    assert [item["qname"] for item in payload["edited_symbols"]] == ["pkg.model.changed"]
    assert [item["qname"] for item in payload["documentation_only_symbols"]] == [
        "pkg.model.documented"
    ]
    assert payload["affected_symbols"] == []


def test_mixed_function_and_module_hunks_are_both_retained(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    base_source = "FLAG = False\n\ndef f():\n    return 1\n"
    tree(repo, base_source)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, check=True)
    base_snapshot = tmp_path / "base-snapshot"
    shutil.copytree(repo, base_snapshot, ignore=shutil.ignore_patterns(".git"))

    (repo / "pkg" / "model.py").write_text(
        "FLAG = True\n\ndef f():\n    return 2\n", encoding="utf-8"
    )
    payload = build_arm(
        instance_id="example-2", arm="candidate",
        base_root=base_snapshot, arm_root=repo,
        base_facts=extract(base_snapshot), arm_facts=extract(repo), profile=PROFILE,
    )
    assert any(site["kind"] == "definition" and site["qname"] == "pkg.model.f"
               for site in payload["edit_sites"])
    assert any(site["kind"] == "file_scope"
               for site in payload["edit_sites"])


def test_stage0_command_routes_to_builder(tmp_path, monkeypatch):
    static = tmp_path / "outputs" / "static" / "case"
    for arm in ("base", "gold", "candidate"):
        path = static / arm / "libcst_facts.json"
        path.parent.mkdir(parents=True)
        path.write_text("[]", encoding="utf-8")
    manifest = {"repo": "example/repo", "arms": {}}
    called = {}
    monkeypatch.setattr(scope_cli, "load_manifest", lambda instance, work: manifest)
    monkeypatch.setattr(scope_cli, "load_profile", lambda repo: PROFILE)
    monkeypatch.setattr(scope_cli, "output_dir", lambda instance, outputs: static)
    monkeypatch.setattr(
        scope_cli, "build_instance",
        lambda instance, actual_manifest, actual_static, profile: called.update({
            "instance": instance, "static": actual_static,
        }) or {"gold": static / "gold" / "stage0_scope.json"},
    )

    assert scope_cli.main([
        "--work", str(tmp_path / "work"),
        "--outputs", str(tmp_path / "outputs"),
        "stage0", "case",
    ]) == 0
    assert called == {"instance": "case", "static": static}
