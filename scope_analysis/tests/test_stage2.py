"""Stage 2: patch profiles -- contracts, effects, change conditions, state,
exposure, and the independence / null / line-shift / firewall guarantees."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from input.models import Profile
from scope_analysis.stage0 import build_arm
from scope_analysis.stage1 import firewall as fw1
from scope_analysis.stage2 import firewall as fw2
from scope_analysis.stage2.pipeline import run_patch_profile
from scope_analysis.stage2.profile import profile_patch
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.factset import FactSet

PROFILE = Profile(repo="ex/pkg", package_roots=["pkg"], hash_extensions=[".py"],
                  skip_dirs=["docs"])
IID = "ex__pkg-1"


def extract(root: Path) -> FactSet:
    return FactSet(LibCSTExtractor().run(root, PROFILE).facts)


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def make_pair(root: Path, base: dict[str, str], changes: dict[str, str | None]):
    """A git checkout of `base` with `changes` applied on top (the patched
    tree), plus a plain copy of `base` (the base tree)."""
    arm = root / "arm"
    for rel, text in {"pkg/__init__.py": "", **base}.items():
        (arm / rel).parent.mkdir(parents=True, exist_ok=True)
        (arm / rel).write_text(text, encoding="utf-8")
    _git(arm, "init", "-q")
    _git(arm, "config", "user.email", "t@example.com")
    _git(arm, "config", "user.name", "T")
    _git(arm, "add", ".")
    _git(arm, "commit", "-qm", "base")
    base_root = root / "base"
    shutil.copytree(arm, base_root, ignore=shutil.ignore_patterns(".git"))
    for rel, text in changes.items():
        path = arm / rel
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    return base_root, arm


def profile_for(root: Path, base: dict, changes: dict) -> dict:
    base_root, arm = make_pair(root, base, changes)
    base_facts, arm_facts = extract(base_root), extract(arm)
    stage0 = build_arm(instance_id=IID, arm="candidate", base_root=base_root, arm_root=arm,
                       base_facts=base_facts, arm_facts=arm_facts, profile=PROFILE)
    return profile_patch(instance_id=IID, stage0=stage0, base_root=base_root,
                         patched_root=arm, base_facts=list(base_facts),
                         patched_facts=list(arm_facts), profile=PROFILE)


def kinds(profile: dict) -> set[str]:
    return {c["kind"] for c in profile["contract_changes"]}


def condition_of(profile: dict, suffix: str) -> str:
    return next(r["change_condition"] for r in profile["change_conditions"]
                if (r["symbol"] or "").endswith(suffix))


# ---- contracts -------------------------------------------------------------------

def test_signature_and_decorator_changes(tmp_path):
    base = {"pkg/m.py": "def load(path, strict=False):\n    return path\n"}
    new = {"pkg/m.py": "import functools\n\n@functools.lru_cache()\n"
                       "async def load(path, mode, *, strict=True):\n    return path\n"}
    p = profile_for(tmp_path, base, new)
    changes = {(c["kind"], c.get("parameter")): c for c in p["contract_changes"]}
    assert changes[("default_value_changed", "strict")]["before"] == "False"
    assert changes[("default_value_changed", "strict")]["after"] == "True"
    assert changes[("parameter_kind_changed", "strict")]["after"] == "keyword_only"
    assert changes[("parameter_added", "mode")]["required"] is True
    assert ("decorator_added", None) in changes and ("sync_async_changed", None) in changes
    assert all(c["confidence"] == "definite" for c in p["contract_changes"])
    assert [i["after"] for i in p["dependency_changes"]["imports"]] == ["import functools"]


def test_property_replaced_by_class_attribute(tmp_path):
    base = {"pkg/m.py": "class Q:\n    @property\n    def ready(self):\n        return bool(self.x)\n"}
    new = {"pkg/m.py": "class Q:\n    ready = False\n"}
    p = profile_for(tmp_path, base, new)
    [change] = [c for c in p["contract_changes"] if c["kind"] == "descriptor_contract_changed"]
    assert (change["before"], change["after"], change["value"]) == \
        ("property_getter", "class_attribute", "False")


def test_class_base_and_settings_dict_key(tmp_path):
    base = {"pkg/m.py": "class A: pass\nclass B: pass\n"
                        "class D(A):\n    spec = {'members': members_opt, 'private': bool_opt}\n"}
    new = {"pkg/m.py": "class A: pass\nclass B: pass\n"
                       "class D(B):\n    spec = {'members': members_opt, 'private': members_opt}\n"}
    p = profile_for(tmp_path, base, new)
    assert {"base_class_removed", "base_class_added"} <= kinds(p)
    [entry] = [c for c in p["contract_changes"] if c["kind"] == "class_attribute_entry_changed"]
    assert (entry["attribute"], entry["key"], entry["before"], entry["after"]) == \
        ("spec", "'private'", "bool_opt", "members_opt")
    assert condition_of(p, ".D") == "class_definition"


# ---- effects and change conditions ----------------------------------------------

QS = ("class QuerySet:\n"
      "    def __init__(self):\n"
      "        self._iterable_class = None\n"
      "    def iterate(self):\n"
      "        return self._iterable_class()\n"
      "    @property\n"
      "    def query(self):\n"
      "        return self._query\n"
      "    @query.setter\n"
      "    def query(self, value):\n"
      "        self._query = value\n")


def test_guarded_write_is_new_condition_with_definite_owner_and_readers(tmp_path):
    new = QS.replace("        self._query = value\n",
                     "        if value.values_select:\n"
                     "            self._iterable_class = ValuesIterable\n"
                     "        self._query = value\n")
    p = profile_for(tmp_path, {"pkg/m.py": QS}, {"pkg/m.py": new})
    record = next(r for r in p["change_conditions"] if r["symbol"].endswith("query"))
    assert record["change_condition"] == "new_condition"
    assert record["new_conditions"] == ["value.values_select"]
    [effect] = p["behavioral_effects"][0]["added"]
    assert (effect["kind"], effect["owner"], effect["owner_confidence"]) == \
        ("attribute_write", "pkg.m.QuerySet", "definite")
    [slot] = p["state_changes"]
    users = {h["qname"].rsplit(".", 1)[-1]: h for h in slot["users"]["hits"]}
    assert users["iterate"]["confidence"] == "definite" and users["iterate"]["modes"] == ["reads"]
    assert users["__init__"]["modes"] == ["writes"]
    [control] = p["control_changes"]
    assert control["controls"][0]["guard_sense"] == "when_true"
    # the edited setter's own users (obj.query = x) are traced by name
    assert p["exposure_surface"]["attribute_users"][0]["attribute"] == "query"


def test_unconditional_write_and_return_shape_change(tmp_path):
    base = {"pkg/m.py": "class C:\n    def get(self):\n        return self.value\n"}
    new = {"pkg/m.py": "class C:\n    def get(self):\n        self.hits = 1\n"
                       "        return normalize(self.value)\n"}
    p = profile_for(tmp_path, base, new)
    assert condition_of(p, "C.get") == "unconditional"
    shapes = {(r["change"], r["value_shape"]) for r in p["return_and_exception_changes"]}
    assert shapes == {("added", "call"), ("removed", "attribute")}


def test_guarded_raise_and_broadened_catch(tmp_path):
    base = {"pkg/m.py": "def parse(x):\n    try:\n        return int(x)\n"
                        "    except KeyError:\n        return None\n"}
    new = {"pkg/m.py": "def parse(x):\n    if x is None:\n        raise ValueError('none')\n"
                       "    try:\n        return int(x)\n    except Exception:\n        return None\n"}
    p = profile_for(tmp_path, base, new)
    changes = {(r["kind"], r["change"], r.get("exception")) for r in
               p["return_and_exception_changes"]}
    assert ("raise", "added", "ValueError") in changes
    assert ("catch", "added", "Exception") in changes and ("catch", "removed", "KeyError") in changes
    # the broadened handler is an unguarded change, so not merely conditional
    assert condition_of(p, "parse") == "unconditional"


def test_calls_in_a_new_condition_test_belong_to_that_condition(tmp_path):
    base = {"pkg/m.py": "def prep(value):\n    return int(value)\n"}
    new = {"pkg/m.py": "def prep(value):\n    if hasattr(value, '_wrapped'):\n"
                       "        value = value._wrapped\n    return int(value)\n"}
    p = profile_for(tmp_path, base, new)
    assert condition_of(p, "prep") == "new_condition"


def test_nested_lambda_change_is_nested_only_for_the_enclosing_function(tmp_path):
    base = {"pkg/m.py": "def where(x, keep):\n    if keep:\n        keep = lambda a, c: a[1]\n"
                        "    return apply(x, keep)\n"}
    new = {"pkg/m.py": base["pkg/m.py"].replace("a[1]", "getattr(x, 'attrs', {})")}
    p = profile_for(tmp_path, base, new)
    assert condition_of(p, "where") == "nested_only"
    assert condition_of(p, "<lambda#1>") == "unconditional"
    lam = next(s for s in p["edit_footprint"]["sites"] if "<lambda" in (s["qname"] or ""))
    assert lam["public"] is False


def test_added_helper_records_where_it_is_used(tmp_path):
    base = {"pkg/m.py": "def run(o):\n    return o\n"}
    new = {"pkg/m.py": "def merge(o):\n    return o\n\ndef run(o):\n    return merge(o)\n"}
    p = profile_for(tmp_path, base, new)
    site = next(s for s in p["edit_footprint"]["sites"] if s["qname"] == "pkg.m.merge")
    assert site["change"] == "added" and condition_of(p, "m.merge") == "new_definition"
    assert [(h["qname"], h["usage"]) for h in site["referenced_from"]["hits"]] == \
        [("pkg.m.run", "call")]
    assert site["placement"]["container_kind"] == "module"


def test_override_relations(tmp_path):
    base = {"pkg/m.py": "class Base:\n    def cols(self, t):\n        return t\n"
                        "class Sub(Base):\n    def cols(self, t):\n        return [t]\n"}
    new = {"pkg/m.py": base["pkg/m.py"].replace("        return t\n", "        return str(t)\n", 1)}
    p = profile_for(tmp_path, base, new)
    [site] = p["exposure_surface"]["per_site"]
    assert [(o["relationship"], o["qname"]) for o in site["overrides"]] == \
        [("overridden_by", "pkg.m.Sub.cols")]


def test_dynamic_attribute_name_is_a_coverage_gap(tmp_path):
    base = {"pkg/m.py": "def setup(o, name):\n    return o\n"}
    new = {"pkg/m.py": "def setup(o, name):\n    setattr(o, name, 1)\n    return o\n"}
    p = profile_for(tmp_path, base, new)
    assert any(g["kind"] == "dynamic_attribute_name" for g in p["coverage"]["gaps"])
    assert p["coverage"]["status"] == "partial"


def test_test_and_script_files_are_artifacts_not_behaviour(tmp_path):
    base = {"pkg/m.py": "def f():\n    return 1\n"}
    new = {"tests/test_m.py": "def test_f():\n    assert True\n",
           "reproduce.py": "print('repro')\n"}
    p = profile_for(tmp_path, base, new)
    roles = {a["path"]: a["role"] for a in p["changed_artifacts"]}
    assert roles["reproduce.py"] == "reproduction_scenario"
    assert all(r["change_condition"] in {"artifact", "non_behavioural"}
               for r in p["change_conditions"])
    assert p["summary_counts"]["behavioural_definition_sites"] == 0


# ---- guarantees -------------------------------------------------------------------

def test_null_patch_gives_an_empty_profile(tmp_path):
    p = profile_for(tmp_path, {"pkg/m.py": QS}, {})
    assert p["edit_footprint"]["sites"] == []
    assert p["contract_changes"] == [] and p["behavioral_effects"] == []
    assert p["state_changes"] == [] and p["change_conditions"] == []


def _strip_lines(value):
    if isinstance(value, dict):
        return {k: _strip_lines(v) for k, v in value.items()
                if "span" not in k and "line" not in k}
    if isinstance(value, list):
        return [_strip_lines(v) for v in value]
    return value


def test_line_shift_keeps_identities_and_behaviour(tmp_path):
    new = QS.replace("        self._query = value\n",
                     "        if value.values_select:\n"
                     "            self._iterable_class = ValuesIterable\n"
                     "        self._query = value\n")
    first = profile_for(tmp_path / "a", {"pkg/m.py": QS}, {"pkg/m.py": new})
    shift = "\n\n\n"
    second = profile_for(tmp_path / "b", {"pkg/m.py": shift + QS}, {"pkg/m.py": shift + new})
    assert _strip_lines(first) == _strip_lines(second)


def make_project(root: Path, monkeypatch, gold: dict, candidate: dict) -> Path:
    import input.profile as profile_module
    base_files = {"pkg/m.py": QS}
    for arm, changes in (("gold", gold), ("candidate", candidate)):
        base_root, arm_root = make_pair(root / "scratch" / arm, base_files, changes)
        base_facts, arm_facts = extract(base_root), extract(arm_root)
        stage0 = build_arm(instance_id=IID, arm=arm, base_root=base_root, arm_root=arm_root,
                           base_facts=base_facts, arm_facts=arm_facts, profile=PROFILE)
        shutil.copytree(arm_root, root / "work" / IID / arm, ignore=shutil.ignore_patterns(".git"))
        static = root / "outputs" / "static" / IID
        (static / arm).mkdir(parents=True)
        arm_facts.write(static / arm / "libcst_facts.json")
        (static / arm / "stage0_scope.json").write_text(json.dumps(stage0))
        if not (root / "work" / IID / "base").exists():
            shutil.copytree(base_root, root / "work" / IID / "base")
            (static / "base").mkdir(parents=True)
            base_facts.write(static / "base" / "libcst_facts.json")
    (root / "input/profiles").mkdir(parents=True)
    (root / "input/profiles/pkg.yaml").write_text("repo: ex/pkg\npackage_roots: [pkg]\n")
    monkeypatch.setattr(profile_module, "PROFILE_DIR", root / "input" / "profiles")
    # Things Stage 2 must never read.
    for rel in (f"outputs/scope/{IID}/expected_scope.json", f"outputs/scope/{IID}/issue_spec.json",
                "cache/scope/issues.jsonl", f"work/{IID}/input_manifest.json"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text('{"SECRET": true}')
    return root


PATCH = {"pkg/m.py": QS.replace("        self._query = value\n",
                                "        if value.values_select:\n"
                                "            self._iterable_class = ValuesIterable\n"
                                "        self._query = value\n")}


def test_same_patch_as_gold_or_candidate_gives_identical_profiles(tmp_path, monkeypatch):
    root = make_project(tmp_path / "proj", monkeypatch, PATCH, PATCH)
    gold = run_patch_profile(IID, "gold", project_root=root)
    cand = run_patch_profile(IID, "candidate", project_root=root)
    a = (gold["out"] / "scope_profile.json").read_bytes()
    b = (cand["out"] / "scope_profile.json").read_bytes()
    assert a == b
    assert b"gold" not in a and b"candidate" not in a
    for audit in (gold["firewall"], cand["firewall"]):
        touched = " ".join(audit["files_accessed"])
        for forbidden in ("expected_scope", "issue_spec", "cache/scope", "input_manifest"):
            assert forbidden not in touched
    assert "work/ex__pkg-1/candidate" not in " ".join(gold["firewall"]["files_accessed"])
    meta = json.loads((root / "outputs/scope" / IID / "stage2_meta.json").read_text())
    assert set(meta["arms"]) == {"gold", "candidate"}


def test_profiles_differ_only_by_their_own_patch(tmp_path, monkeypatch):
    other = {"pkg/m.py": QS.replace("        return self._query\n",
                                    "        return self._query or None\n")}
    root = make_project(tmp_path / "proj", monkeypatch, PATCH, other)
    gold = run_patch_profile(IID, "gold", project_root=root)["profile"]
    first = (root / "outputs/scope" / IID / "gold/scope_profile.json").read_bytes()
    run_patch_profile(IID, "candidate", project_root=root)
    shutil.rmtree(root / "work" / IID / "candidate")          # the other arm vanishes
    run_patch_profile(IID, "gold", project_root=root)
    assert (root / "outputs/scope" / IID / "gold/scope_profile.json").read_bytes() == first
    assert condition_of(gold, "query") == "new_condition"


def test_stage2_firewall_refuses_other_arm_issue_and_stage1(tmp_path, monkeypatch):
    root = make_project(tmp_path / "proj", monkeypatch, PATCH, PATCH)
    with fw2.PatchFirewall(root, IID, arm="gold"):
        (root / "work" / IID / "gold/pkg/m.py").read_text()
        (root / "outputs/static" / IID / "base/libcst_facts.json").read_text()
        for forbidden in (f"work/{IID}/candidate/pkg/m.py",
                          f"outputs/static/{IID}/candidate/stage0_scope.json",
                          f"outputs/scope/{IID}/expected_scope.json",
                          f"outputs/scope/{IID}/issue_spec.json",
                          "cache/scope/issues.jsonl", f"work/{IID}/input_manifest.json"):
            with pytest.raises(fw2.FirewallViolation):
                (root / forbidden).read_text()


def test_stage1_firewall_refuses_stage2_profiles(tmp_path, monkeypatch):
    root = make_project(tmp_path / "proj", monkeypatch, PATCH, PATCH)
    run_patch_profile(IID, "gold", project_root=root)
    with fw1.Firewall(root, IID):
        (root / "outputs/scope" / IID / "expected_scope.json").read_text()   # its own output
        for arm in ("gold", "candidate"):
            with pytest.raises(fw1.FirewallViolation):
                (root / "outputs/scope" / IID / arm / "scope_profile.json").read_text()


def test_setter_edit_counts_writers_and_getter_edit_counts_readers(tmp_path):
    other = ("class User:\n"
             "    def reads(self, qs):\n        return qs.query\n"
             "    def writes(self, qs, q):\n        qs.query = q\n")
    new = QS.replace("        self._query = value\n", "        self._query = value or None\n")
    p = profile_for(tmp_path / "s", {"pkg/m.py": QS, "pkg/u.py": other}, {"pkg/m.py": new})
    [surface] = p["exposure_surface"]["attribute_users"]
    assert surface["users"]["modes_counted"] == ["writes"]
    assert {h["qname"] for h in surface["users"]["hits"]} == {"pkg.u.User.writes"}
    new = QS.replace("        return self._query\n", "        return self._query or None\n")
    p = profile_for(tmp_path / "g", {"pkg/m.py": QS, "pkg/u.py": other}, {"pkg/m.py": new})
    [surface] = p["exposure_surface"]["attribute_users"]
    assert surface["users"]["modes_counted"] == ["reads"]
    assert {h["qname"] for h in surface["users"]["hits"]} == {"pkg.u.User.reads"}


def test_owner_unknown_write_folds_into_the_writer_classes_known_slot(tmp_path):
    base = {"pkg/m.py": "class QS:\n"
                        "    def setq(self, v):\n        self._q = v\n"
                        "    def values(self):\n        clone = self._chain()\n        return clone\n"
                        "class Other:\n    def touch(self, obj):\n        return obj\n"}
    new = {"pkg/m.py": base["pkg/m.py"]
           .replace("        self._q = v\n", "        self._q = v\n        self._fields = None\n")
           .replace("        return clone\n", "        clone._fields = ('a',)\n        return clone\n")
           .replace("        return obj\n", "        obj._fields = ()\n        return obj\n")}
    p = profile_for(tmp_path, base, new)
    slots = {s["slot"]: s for s in p["state_changes"]}
    assert set(slots) == {"QS._fields", "?._fields"}
    merged = {(c["symbol"].rsplit(".", 1)[-1], c["owner_confidence"])
              for c in slots["QS._fields"]["changes"]}
    assert merged == {("setq", "definite"), ("values", "possible")}
    assert [c["symbol"] for c in slots["?._fields"]["changes"]] == ["pkg.m.Other.touch"]


# ---- audit fixes -------------------------------------------------------------------

def test_inline_conditional_keeping_old_value_is_new_condition(tmp_path):
    base = {"pkg/m.py": "def where(x, keep):\n    if keep:\n        keep = lambda a, c: a[1]\n"
                        "    return keep\n\ndef pick(a):\n    return a[1]\n"}
    new = {"pkg/m.py": base["pkg/m.py"]
           .replace("lambda a, c: a[1]", "lambda a, c: a[1] if len(a) > 1 else {}")
           .replace("    return a[1]\n", "    return a[1] if len(a) > 1 else {}\n")}
    p = profile_for(tmp_path, base, new)
    assert condition_of(p, "<lambda#1>") == "new_condition"
    assert condition_of(p, "m.pick") == "new_condition"
    # a return that changes for every input stays unconditional
    other = {"pkg/m.py": base["pkg/m.py"].replace("    return a[1]\n",
                                                  "    return getattr(a, 'x', {})\n")}
    q = profile_for(tmp_path / "q", base, other)
    assert condition_of(q, "m.pick") == "unconditional"


def test_dotted_writes_are_not_folded_into_the_writer_class(tmp_path):
    base = {"pkg/m.py": "class QS:\n    def setq(self, v):\n        self._q = v\n"
                        "    def values(self):\n        clone = self._chain()\n        return clone\n"}
    new = {"pkg/m.py": base["pkg/m.py"]
           .replace("        self._q = v\n", "        self._q = v\n        self._fields = None\n")
           .replace("        return clone\n",
                    "        clone.query._fields = ('a',)\n        return clone\n")}
    p = profile_for(tmp_path, base, new)
    slots = {s["slot"]: s for s in p["state_changes"]}
    assert [c["symbol"].rsplit(".", 1)[-1] for c in slots["QS._fields"]["changes"]] == ["setq"]
    assert [c["symbol"].rsplit(".", 1)[-1] for c in slots["?._fields"]["changes"]] == ["values"]


def test_rewriting_an_existing_attribute_is_not_reported_as_new_state(tmp_path):
    base = {"pkg/m.py": "class Query:\n    def __init__(self):\n        self.select = ()\n"
                        "    def clear(self):\n        self.select = ()\n"}
    new = {"pkg/m.py": base["pkg/m.py"].replace(
        "    def __init__(self):\n        self.select = ()\n",
        "    def __init__(self):\n        self.kind = None\n        self.select = ()\n"
        "        self.select = ()\n")}
    p = profile_for(tmp_path, base, new)
    slots = {s["slot"]: s for s in p["state_changes"]}
    assert slots["Query.select"]["changes"][0]["previously_written_here"] is True
    assert slots["Query.select"]["exists_in_base"] is True
    assert slots["Query.kind"]["exists_in_base"] is False


def test_overrides_reach_grandparents_and_same_named_subclasses(tmp_path):
    base = {"pkg/a.py": "class Documenter:\n    def __init__(self):\n        self.o = 1\n"
                        "class Mixin:\n    pass\n"
                        "class Middle(Documenter):\n    pass\n"
                        "class ClassDocumenter(Mixin, Middle):\n"
                        "    def __init__(self):\n        self.o = 2\n",
            "pkg/b.py": "from pkg.a import ClassDocumenter\n"
                        "class Editor(ClassDocumenter):\n    def __init__(self):\n        self.o = 3\n",
            "pkg/c.py": "from pkg.a import ClassDocumenter\n"
                        "class Editor(ClassDocumenter):\n    pass\n"}
    new = {"pkg/a.py": base["pkg/a.py"].replace("self.o = 2", "self.o = 4")}
    p = profile_for(tmp_path, base, new)
    [site] = p["exposure_surface"]["per_site"]
    found = {(o["relationship"], o["qname"], o["confidence"]) for o in site["overrides"]}
    assert ("overrides", "pkg.a.Documenter.__init__", "possible") in found
    assert ("overridden_by", "pkg.b.Editor.__init__", "possible") in found


def test_class_name_access_counts_as_definite_use(tmp_path):
    base = {"pkg/m.py": "class Base:\n    spec = {}\n"
                        "class Doc(Base):\n    spec = {'a': 1}\n"
                        "class Sub(Doc):\n    pass\n"
                        "class Other:\n    spec = dict(Doc.spec)\n"
                        "class Third:\n    spec = dict(Sub.spec)\n"
                        "class Fourth:\n    spec = dict(Base.spec)\n"}
    new = {"pkg/m.py": base["pkg/m.py"].replace("{'a': 1}", "{'a': 2}")}
    p = profile_for(tmp_path, base, new)
    [surface] = p["exposure_surface"]["attribute_users"]
    hits = {h["qname"]: h["confidence"] for h in surface["users"]["hits"]}
    assert hits["pkg.m.Other"] == "definite"          # Doc.spec: the owner itself
    assert hits["pkg.m.Third"] == "possible"          # Sub.spec: inherits Doc's value
    assert hits["pkg.m.Fourth"] == "weak"             # Base.spec: Base's own dict


# ---- name-based callers, inheritance, skipped parents, existing attributes ------

def test_existing_attribute_written_through_unknown_owner_is_not_new(tmp_path):
    base = {"pkg/m.py": "class Query:\n    def __init__(self):\n        self.combined = ()\n"
                        "    def clone(self):\n        obj = object()\n        return obj\n"}
    new = {"pkg/m.py": base["pkg/m.py"].replace(
        "        obj = object()\n", "        obj = object()\n        obj.combined = (1,)\n")}
    p = profile_for(tmp_path, base, new)
    [slot] = p["state_changes"]
    assert slot["slot"] == "?.combined"
    assert slot["exists_in_base"] is True
    assert slot["owner_by_name"] == ["pkg.m.Query"]


def test_unknown_owner_attribute_nobody_sets_stays_unknown(tmp_path):
    base = {"pkg/m.py": "class Query:\n    def clone(self):\n        obj = object()\n"
                        "        return obj\n"}
    new = {"pkg/m.py": base["pkg/m.py"].replace(
        "        obj = object()\n", "        obj = object()\n        obj.fresh = 1\n")}
    p = profile_for(tmp_path, base, new)
    [slot] = p["state_changes"]
    assert slot.get("exists_in_base") is None and slot.get("owner_by_name") is None


def test_unique_method_called_through_an_attribute_chain_is_found_by_name(tmp_path):
    base = {"pkg/q.py": "class Query:\n    def set_empty(self):\n        self.empty = True\n",
            "pkg/qs.py": "class QuerySet:\n    def none(self):\n        clone = self._chain()\n"
                         "        clone.query.set_empty()\n        return clone\n"
                         "    def _chain(self):\n        return self\n"}
    new = {"pkg/q.py": base["pkg/q.py"].replace("self.empty = True",
                                                 "self.empty = True\n        self.done = 1")}
    p = profile_for(tmp_path, base, new)
    [site] = p["exposure_surface"]["per_site"]
    assert [i["qname"] for i in site["name_callers"]["items"]] == ["pkg.qs.QuerySet.none"]
    assert site["name_callers"]["items"][0]["confidence"] == "possible"


def test_ambiguous_or_generic_names_are_not_matched_by_name(tmp_path):
    base = {"pkg/a.py": "class A:\n    def refresh(self):\n        return 1\n",
            "pkg/b.py": "class B:\n    def refresh(self):\n        return 2\n",
            "pkg/c.py": "def use(x):\n    return x.refresh()\n"}
    new = {"pkg/a.py": base["pkg/a.py"].replace("return 1", "return 3")}
    p = profile_for(tmp_path, base, new)
    [site] = p["exposure_surface"]["per_site"]
    assert site["name_callers"]["count"] == 0          # two definitions named refresh


def test_subclasses_that_run_an_edited_method_are_inherited_by(tmp_path):
    base = {"pkg/ops.py":
            "class ModelOperation:\n    def reduce(self, op):\n        return False\n"
            "class ModelOptionOperation(ModelOperation):\n"
            "    def reduce(self, op):\n        return super().reduce(op)\n"
            "class AlterTogether(ModelOptionOperation):\n    pass\n"
            "class AlterUnique(AlterTogether):\n    pass\n"
            "class CreateModel(ModelOperation):\n"
            "    def reduce(self, op):\n        return True\n"
            "class AfterCreate(CreateModel):\n    pass\n"}
    new = {"pkg/ops.py": base["pkg/ops.py"].replace("return False", "return op is None", 1)}
    p = profile_for(tmp_path, base, new)
    [site] = p["exposure_surface"]["per_site"]
    found = {i["qname"] for i in site["inherited_by"]}
    # ModelOptionOperation overrides but calls super(): the chain continues;
    # CreateModel replaces reduce without super(): its branch stops.
    assert found == {"pkg.ops.AlterTogether", "pkg.ops.AlterUnique"}


def test_super_with_an_ancestor_skips_the_parents_in_between(tmp_path):
    base = {"pkg/ops.py":
            "class Operation:\n    def reduce(self, op):\n        return False\n"
            "class ModelOperation(Operation):\n    def reduce(self, op):\n        return 1\n"
            "class ModelOptionOperation(ModelOperation):\n"
            "    def reduce(self, op):\n        return super().reduce(op)\n"
            "class AlterUnique(ModelOptionOperation):\n    pass\n"}
    new = {"pkg/ops.py": base["pkg/ops.py"].replace(
        "class AlterUnique(ModelOptionOperation):\n    pass\n",
        "class AlterUnique(ModelOptionOperation):\n"
        "    def reduce(self, op):\n        return super(ModelOperation, self).reduce(op)\n")}
    p = profile_for(tmp_path, base, new)
    [skip] = p["skipped_implementations"]
    assert skip["symbol"] == "pkg.ops.AlterUnique.reduce"
    assert [m["qname"] for m in skip["skipped"]] == ["pkg.ops.ModelOptionOperation.reduce",
                                                     "pkg.ops.ModelOperation.reduce"]
    assert p["summary_counts"]["skipped_implementations"] == 1


def test_plain_super_skips_nothing(tmp_path):
    base = {"pkg/ops.py":
            "class ModelOperation:\n    def reduce(self, op):\n        return 1\n"
            "class AlterUnique(ModelOperation):\n    pass\n"}
    new = {"pkg/ops.py": base["pkg/ops.py"].replace(
        "class AlterUnique(ModelOperation):\n    pass\n",
        "class AlterUnique(ModelOperation):\n"
        "    def reduce(self, op):\n        return super().reduce(op) or "
        "super(AlterUnique, self).reduce(op)\n")}
    p = profile_for(tmp_path, base, new)
    assert p["skipped_implementations"] == []
