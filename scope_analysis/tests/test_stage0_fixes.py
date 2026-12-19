"""Tests for the Stage 0 completion fixes.

Covered: per-line hunk mapping, decorator spans, module-level gaps,
UNPARSEABLE fail-closed, shared seed spans, real per-file status,
package-aware file roles, nested definitions in class blocks, direction-aware
CodeQL relations, stale-evidence guards, and relate seed independence.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import static_analysis.extractors.cst as cst_module
from input.models import Profile
from scope_analysis.stage0 import build_arm, classify_file
from static_analysis.changes import compare_definitions, seed_facts
from static_analysis.cli import _exact_seed_spans
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.factset import FactSet
from static_analysis.schema import Fact, FactKind, Observation, Span, Symbol

PROFILE = Profile(
    repo="example/repo",
    package_roots=["pkg"],
    hash_extensions=[".py"],
    skip_dirs=["tests", "docs"],
)
GIT_ID = ["-c", "user.email=test@example.com", "-c", "user.name=Test"]


def extract(root: Path) -> FactSet:
    return FactSet(LibCSTExtractor().run(root, PROFILE).facts)


def write_tree(root: Path, source: str) -> Path:
    (root / "pkg").mkdir(parents=True, exist_ok=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "model.py").write_text(source, encoding="utf-8")
    return root


def git_commit(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", *GIT_ID, "add", "."], cwd=root, check=True)
    subprocess.run(["git", *GIT_ID, "commit", "-qm", "base"], cwd=root, check=True)


def patched_repo(tmp_path: Path, base: str, arm: str) -> tuple[Path, Path]:
    """(base snapshot, git worktree holding the uncommitted patch)."""
    repo = write_tree(tmp_path / "repo", base)
    git_commit(repo)
    snapshot = tmp_path / "base"
    shutil.copytree(repo, snapshot, ignore=shutil.ignore_patterns(".git"))
    (repo / "pkg" / "model.py").write_text(arm, encoding="utf-8")
    return snapshot, repo


def stage0(tmp_path: Path, base: str, arm: str, **kwargs) -> dict:
    snapshot, repo = patched_repo(tmp_path, base, arm)
    return build_arm(
        instance_id="case", arm="candidate", base_root=snapshot, arm_root=repo,
        base_facts=extract(snapshot), arm_facts=extract(repo), profile=PROFILE,
        **kwargs,
    )


def file_sites(payload: dict) -> list[dict]:
    return [site for site in payload["edit_sites"] if site["kind"] == "file_scope"]


def gap_kinds(payload: dict) -> list[str]:
    return [gap["kind"] for gap in payload["coverage"]["gaps"]]


# ---- hunk mapping ---------------------------------------------------------

def test_adjacent_module_line_is_not_swallowed_by_changed_signature(tmp_path):
    payload = stage0(
        tmp_path,
        "FLAG = False\ndef f():\n    return 1\n",
        "FLAG = True\ndef f(x=1):\n    return 1\n",
    )
    [site] = file_sites(payload)
    assert site["after_lines"] == [1]
    assert site["statement_kinds"] == ["assignment"]
    assert site["edit_nature"] == "code"
    assert "module_level_edit_not_seeded" in gap_kinds(payload)
    assert payload["coverage"]["changed_lines"]["unmapped"] == 0
    assert [s["qname"] for s in payload["edit_sites"] if s["kind"] == "definition"] == [
        "pkg.model.f"
    ]


def test_decorator_line_maps_to_its_definition(tmp_path):
    payload = stage0(
        tmp_path,
        "import functools\n\ndef f(x):\n    return x\n",
        "import functools\n\n@functools.lru_cache(maxsize=None)\ndef f(x):\n    return x\n",
    )
    assert file_sites(payload) == []
    [site] = payload["edit_sites"]
    assert site["facets"] == ["decorators"]
    assert site["after_span"]["start_line"] == 3          # decorator, not `def`
    [seed] = payload["seed_manifest"]["arm"]
    assert seed["span"]["start_line"] == 3


def test_added_decorated_function_has_no_orphan_decorator_line(tmp_path):
    payload = stage0(
        tmp_path,
        "def g():\n    return 1\n",
        "def g():\n    return 1\n\n\n@staticmethod\ndef h():\n    return 2\n",
    )
    assert file_sites(payload) == []
    assert payload["coverage"]["changed_lines"]["unmapped"] == 0


def test_import_only_change_is_explicit_gap(tmp_path):
    payload = stage0(
        tmp_path,
        "import os\n\ndef f():\n    return 1\n",
        "import os, sys\n\ndef f():\n    return 1\n",
    )
    [site] = file_sites(payload)
    assert site["statement_kinds"] == ["import"]
    assert payload["seed_manifest"] == {"base": [], "arm": []}
    assert gap_kinds(payload) == ["module_level_edit_not_seeded"]


def test_module_comment_is_documentation_not_gap(tmp_path):
    payload = stage0(
        tmp_path,
        "# old note\nX = 1\n",
        "# new note\nX = 1\n",
    )
    [site] = file_sites(payload)
    assert site["edit_nature"] == "documentation"
    assert site["statement_kinds"] == ["comment"]
    assert gap_kinds(payload) == []


def test_blank_only_hunk_still_has_a_site(tmp_path):
    payload = stage0(tmp_path, "X = 1\nY = 2\n", "X = 1\n\nY = 2\n")
    [site] = file_sites(payload)
    assert site["edit_nature"] == "whitespace"
    assert gap_kinds(payload) == []


# ---- definition comparison ------------------------------------------------

def test_unparseable_body_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(cst_module, "semantic_hash", lambda source: None)
    base = extract(write_tree(tmp_path / "base", "def f():\n    return 1\n"))
    arm = extract(write_tree(tmp_path / "arm", "def f():\n    return 2\n"))
    [change] = compare_definitions(base, arm)
    assert change.change == "modified"
    assert "unparseable_body" in change.facets
    assert seed_facts([change], "arm")


def test_unparseable_unchanged_body_is_not_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(cst_module, "semantic_hash", lambda source: None)
    base = extract(write_tree(tmp_path / "base", "def f():\n    return 1\n"))
    arm = extract(write_tree(tmp_path / "arm", "def f():\n    return 1\n"))
    assert compare_definitions(base, arm) == []


def test_method_under_if_block_does_not_mark_class(tmp_path):
    base = extract(write_tree(
        tmp_path / "base",
        "class C:\n    flag = 1\n    if True:\n        def f(self):\n            return 1\n",
    ))
    arm = extract(write_tree(
        tmp_path / "arm",
        "class C:\n    flag = 1\n    if True:\n        def f(self):\n            return 2\n",
    ))
    assert [(c.qname, c.facets) for c in compare_definitions(base, arm)] == [
        ("pkg.model.C.f", ("body",))
    ]


def test_seed_manifest_matches_spans_sent_to_codeql(tmp_path):
    source = (
        "class C:\n"
        "    a = 1\n"
        "    @property\n"
        "    def v(self):\n"
        "        return 1\n"
        "    b = 2\n"
    )
    payload = stage0(tmp_path, source, source.replace("b = 2", "b = 3")
                     .replace("return 1", "return 2"))
    arm = extract(tmp_path / "repo")
    changes = compare_definitions(extract(tmp_path / "base"), arm)
    sent = _exact_seed_spans(seed_facts(changes, "arm"), arm)
    recorded = sorted(
        (s["span"]["file"], s["span"]["start_line"], s["span"]["end_line"])
        for s in payload["seed_manifest"]["arm"]
    )
    assert recorded == sent
    # Class header seed stops before the first method's decorator (line 3).
    assert ("pkg/model.py", 1, 2) in sent
    assert ("pkg/model.py", 3, 5) in sent


# ---- per-file status and roles ---------------------------------------------

def test_parse_failure_is_not_reported_as_analysed(tmp_path):
    snapshot, repo = patched_repo(tmp_path, "def f():\n    return 1\n",
                                  "def f(:\n    return 1\n")
    result = LibCSTExtractor().run(repo, PROFILE)
    payload = build_arm(
        instance_id="case", arm="candidate", base_root=snapshot, arm_root=repo,
        base_facts=extract(snapshot), arm_facts=result.facts, profile=PROFILE,
        base_gaps=[], arm_gaps=result.gaps,
    )
    [record] = [f for f in payload["file_changes"] if f["path"] == "pkg/model.py"]
    assert record["libcst_status"] == "parse_failed"
    assert record["structurally_analysed"] is False
    assert "libcst_parse_failed" in gap_kinds(payload)


@pytest.mark.parametrize("path, roots, role", [
    ("django/test/utils.py", ["django"], "production_source"),
    ("sphinx/testing/fixtures.py", ["sphinx"], "production_source"),
    ("xarray/tests/test_core.py", ["xarray"], "test"),
    ("pkg/conftest.py", ["pkg"], "test"),
    ("conftest.py", ["pkg"], "test"),
    ("tests/test_model.py", ["pkg"], "test"),
    ("test_app/__init__.py", ["pkg"], "test"),
    ("edge_cases.py", ["pkg"], "auxiliary_script"),
    ("reproduce_error.py", ["pkg"], "reproduction_scenario"),
    ("reproducible_build.py", ["pkg"], "auxiliary_script"),
    ("setup.py", ["pkg"], "configuration_or_build"),
    ("requirements/testing.txt", ["pkg"], "configuration_or_build"),
    ("requirements.txt", ["pkg"], "configuration_or_build"),
    ("docs/guide.rst", ["pkg"], "documentation"),
    ("CHANGES", ["pkg"], "documentation"),
])
def test_file_roles_respect_package_roots(path, roots, role):
    profile = Profile(repo="x/y", package_roots=roots, hash_extensions=[".py"],
                      skip_dirs=[])
    assert classify_file(path, profile)[0] == role


def test_scripts_outside_package_are_unexecuted_artifacts(tmp_path):
    snapshot, repo = patched_repo(tmp_path, "def f():\n    return 1\n",
                                  "def f():\n    return 2\n")
    (repo / "edge_cases.py").write_text("print(1)\n", encoding="utf-8")
    payload = build_arm(
        instance_id="case", arm="candidate", base_root=snapshot, arm_root=repo,
        base_facts=extract(snapshot), arm_facts=extract(repo), profile=PROFILE,
    )
    [artifact] = payload["changed_artifacts"]
    assert artifact["path"] == "edge_cases.py"
    assert artifact["role"] == "auxiliary_script"
    assert artifact["verification_status"] == "not_executed"


# ---- CodeQL relations --------------------------------------------------------

BASE_SRC = (
    "def helper():\n    return 1\n\n"
    "def f():\n    return helper()\n\n"
    "def caller():\n    return f()\n\n"
    "def top():\n    return caller()\n"
)
ARM_SRC = BASE_SRC.replace("    return helper()", "    return helper() + 1")


def fact(kind, subject, line, obj, **attrs) -> Fact:
    return Fact(
        kind=kind,
        subject=Symbol(qname=subject, span=Span(file="pkg/model.py",
                                                start_line=line, end_line=line)),
        object=Symbol(qname=obj),
        relation=kind.value,
        attrs=attrs,
        confidence="possible",
        observations=(Observation(tool="codeql", tool_version="stub"),),
    )


def write_codeql(folder: Path, payload: dict, *, pair="candidate", base_facts=(),
                 arm_facts=(), spans=None, gaps=None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for side, prefix, facts in (("base", "base_", base_facts), ("arm", "", arm_facts)):
        seeds = payload["seed_manifest"][side]
        recorded = spans[side] if spans else [
            [s["span"]["file"], s["span"]["start_line"], s["span"]["end_line"]]
            for s in seeds
        ]
        meta = {"seed_spans": recorded}
        if pair:
            meta["pair"] = pair
        (folder / f"{prefix}codeql_meta.json").write_text(json.dumps(meta))
        FactSet(list(facts)).write(folder / f"{prefix}codeql_facts.json")
        (folder / f"{prefix}codeql_gaps.json").write_text(json.dumps(
            (gaps or {}).get(side, [])))


def codeql_case(tmp_path, **kwargs):
    snapshot, repo = patched_repo(tmp_path, BASE_SRC, ARM_SRC)
    common = dict(instance_id="case", arm="candidate", base_root=snapshot,
                  arm_root=repo, base_facts=extract(snapshot),
                  arm_facts=extract(repo), profile=PROFILE)
    first = build_arm(**common)
    static = tmp_path / "static"
    facts = [
        fact(FactKind.CALLS, "pkg.model.caller", 8, "pkg.model.f", calldirection="inbound"),
        fact(FactKind.CALLS, "pkg.model.f", 5, "pkg.model.helper", calldirection="outbound"),
        fact(FactKind.STATICALLY_REACHABLE_FROM, "pkg.model.f", 4, "pkg.model.top",
             distance="2"),
        fact(FactKind.CONTROLS, "pkg.model.f", 5, "pkg.model.helper"),
    ]
    write_codeql(static / "candidate", first, base_facts=facts, arm_facts=facts, **kwargs)
    return build_arm(**common, static_dir=static)


def test_affected_symbols_are_callers_and_upstream_only(tmp_path):
    payload = codeql_case(tmp_path)
    assert payload["coverage"]["codeql_status"] == "available"
    affected = {(a["qname"], a["relation"]) for a in payload["affected_symbols"]}
    assert affected == {("pkg.model.caller", "caller"),
                        ("pkg.model.top", "upstream_reachable")}
    downstream = {(d["qname"], d["relation"]) for d in payload["downstream_dependencies"]}
    assert downstream == {("pkg.model.helper", "callee"),
                          ("pkg.model.helper", "guarded_call")}
    [caller] = [a for a in payload["affected_symbols"] if a["relation"] == "caller"]
    assert caller["sides"] == ["arm", "base"]
    assert caller["connected_to_stable_ids"] == [payload["edited_symbols"][0]["stable_id"]]
    assert [file["codeql_status"] for file in payload["file_changes"]] == ["seeded"]


def test_codeql_without_pair_metadata_is_not_used(tmp_path):
    payload = codeql_case(tmp_path, pair=None)
    assert payload["coverage"]["codeql_status"] == "stale_layout"
    assert payload["affected_symbols"] == []
    assert "codeql_stale_layout" in gap_kinds(payload)


def test_codeql_with_different_seeds_is_not_used(tmp_path):
    payload = codeql_case(tmp_path, spans={"base": [["pkg/model.py", 1, 99]],
                                           "arm": [["pkg/model.py", 1, 99]]})
    assert payload["coverage"]["codeql_status"] == "stale_seeds"
    assert payload["affected_symbols"] == []


def test_blanket_codeql_gap_marks_unavailable(tmp_path):
    blanket = [{"tool": "codeql", "kinds": ["calls"], "scope": ".",
                "severity": "absent", "reason": "the codeql CLI is not on PATH"}]
    payload = codeql_case(tmp_path, gaps={"base": blanket, "arm": blanket})
    assert payload["coverage"]["codeql_status"] == "unavailable"
    assert payload["affected_symbols"] == []
    assert "codeql_unavailable" in gap_kinds(payload)


def test_getter_and_setter_relations_resolve_by_span(tmp_path):
    source = (
        "class C:\n"
        "    @property\n"
        "    def v(self):\n"
        "        return self._v\n"
        "    @v.setter\n"
        "    def v(self, x):\n"
        "        self._v = x\n"
    )
    arm_source = source.replace("return self._v", "return self._v or 0") \
        .replace("self._v = x", "self._v = int(x)")
    snapshot, repo = patched_repo(tmp_path, source, arm_source)
    common = dict(instance_id="case", arm="candidate", base_root=snapshot,
                  arm_root=repo, base_facts=extract(snapshot),
                  arm_facts=extract(repo), profile=PROFILE)
    first = build_arm(**common)
    setter_call = fact(FactKind.CALLS, "pkg.model.C.v", 7, "builtins.int",
                       calldirection="outbound")
    static = tmp_path / "static"
    write_codeql(static / "candidate", first, arm_facts=[setter_call])
    payload = build_arm(**common, static_dir=static)
    [dependency] = payload["downstream_dependencies"]
    setter_id = next(s["stable_id"] for s in payload["edited_symbols"]
                     if s["definition_role"] == "property_setter")
    assert dependency["connected_to_stable_ids"] == [setter_id]
    assert dependency["identity_resolution"] == ["span"]


# ---- relate orchestration + end-to-end ---------------------------------------

class _StubResult:
    def __init__(self, facts):
        self.facts, self.gaps, self.seconds = facts, [], 0.0


def test_extract_relate_diff_stage0_with_independent_seeds(tmp_path, monkeypatch):
    """Full CLI sequence on a synthetic instance, CodeQL replaced by a stub."""
    import static_analysis.cli as cli
    import static_analysis.extractors.codeql as codeql_module

    base_src = "def f():\n    return 1\n\ndef g():\n    return 2\n\ndef h():\n    return f() + g()\n"
    arms = {
        "base": base_src,
        "gold": base_src.replace("return 1", "return 10"),
        "candidate": base_src.replace("return 2", "return 20"),
    }
    work = tmp_path / "work" / "case"
    seed_repo = write_tree(tmp_path / "seed", base_src)
    git_commit(seed_repo)
    manifest = {"repo": "example/repo", "arms": {}}
    for arm, source in arms.items():
        root = work / arm
        shutil.copytree(seed_repo, root)
        (root / "pkg" / "model.py").write_text(source, encoding="utf-8")
        manifest["arms"][arm] = {"path": str(root), "source_hash": f"hash-{arm}",
                                 "files_changed": [] if arm == "base" else ["pkg/model.py"]}
    (work / "input_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    calls: list[tuple[str, list]] = []

    class StubExtractor:
        name, version, queries = "codeql", "stub", ["calls"]

        def __init__(self, span_index, seed_qnames, seed_spans=None, **_):
            self.index, self.seed_spans = span_index, list(seed_spans or [])

        def capabilities(self, profile):
            return {}

        def run(self, root, profile):
            calls.append((Path(root).name, self.seed_spans))
            facts = []
            for path, lo, _hi in self.seed_spans:
                target = self.index.resolve(path, lo)
                facts.append(fact(FactKind.CALLS, "pkg.model.h", 8, target,
                                  calldirection="inbound"))
            return _StubResult(facts)

    monkeypatch.setattr(cli, "load_profile", lambda repo: PROFILE)
    monkeypatch.setattr(codeql_module, "CodeQLExtractor", StubExtractor)
    monkeypatch.setattr(codeql_module, "find_codeql", lambda binary=None: "/stub/codeql")

    common = ["--work", str(tmp_path / "work"), "--outputs", str(tmp_path / "outputs")]
    assert cli.main([*common, "extract", "case", "--force"]) == 0
    assert cli.main([*common, "relate", "case", "--cache", str(tmp_path / "cache")]) == 0
    assert cli.main([*common, "diff", "case"]) == 0

    # Four CodeQL runs: base/gold for the gold pair, base/candidate for the
    # candidate pair.  Each pair sees only its own edited function.
    seeded = [(root, sorted(lo for _, lo, _ in spans)) for root, spans in calls]
    assert seeded == [("base", [1]), ("gold", [1]), ("base", [4]), ("candidate", [4])]

    static = tmp_path / "outputs" / "static" / "case"
    for arm, edited in (("gold", "pkg.model.f"), ("candidate", "pkg.model.g")):
        payload = json.loads((static / arm / "stage0_scope.json").read_text())
        assert payload["coverage"]["codeql_status"] == "available"
        assert [s["qname"] for s in payload["edited_symbols"]] == [edited]
        assert [(a["qname"], a["connected_to"]) for a in payload["affected_symbols"]] == [
            ("pkg.model.h", edited)
        ]
        assert payload["coverage"]["changed_lines"]["unmapped"] == 0
        assert (static / arm / "delta.json").exists()


def test_untracked_os_noise_is_ignored_but_listed(tmp_path):
    snapshot, repo = patched_repo(tmp_path, "def f():\n    return 1\n",
                                  "def f():\n    return 2\n")
    (repo / ".DS_Store").write_bytes(b"\x00\x01")
    (repo / "pkg" / "__pycache__").mkdir()
    (repo / "pkg" / "__pycache__" / "model.cpython-312.pyc").write_bytes(b"\x00")
    payload = build_arm(
        instance_id="case", arm="candidate", base_root=snapshot, arm_root=repo,
        base_facts=extract(snapshot), arm_facts=extract(repo), profile=PROFILE,
    )
    assert [f["path"] for f in payload["file_changes"]] == ["pkg/model.py"]
    assert payload["changed_artifacts"] == []
    assert payload["coverage"]["ignored_untracked_files"] == [
        ".DS_Store", "pkg/__pycache__/model.cpython-312.pyc"
    ]


def test_line_shift_does_not_change_decorated_definition_identity(tmp_path):
    """Decorator positions are evidence (Span), never identity (attrs)."""
    from static_analysis.diff import delta
    from static_analysis.factset import GapIndex

    tail = "\n\n@staticmethod\ndef g():\n    return 2\n"
    base = extract(write_tree(tmp_path / "base", "def f():\n    return 1\n" + tail))
    arm = extract(write_tree(tmp_path / "arm",
                             "def f():\n    x = 1\n    y = 2\n    return x + y\n" + tail))
    [g_fact] = [f for f in arm if f.subject.qname == "pkg.model.g"
                and f.kind is FactKind.DEFINES]
    assert "decorated_start_line" not in g_fact.attrs
    assert g_fact.subject.span.decorated_start_line == g_fact.subject.span.start_line - 1

    result = delta(base, arm, GapIndex([]))
    moved = {m.before.subject.qname for m in result.modified}
    assert "pkg.model.g" not in moved
    assert not any(f.subject.qname == "pkg.model.g" for f in result.added + result.removed)


# ---- relation context: role, call form, attribute-user gaps ------------------

def with_codeql(tmp_path, base_src, arm_src, make_facts, extra_files=None):
    snapshot, repo = patched_repo(tmp_path, base_src, arm_src)
    for rel, text in (extra_files or {}).items():
        for root in (snapshot, repo):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
    common = dict(instance_id="case", arm="candidate", base_root=snapshot,
                  arm_root=repo, base_facts=extract(snapshot),
                  arm_facts=extract(repo), profile=PROFILE)
    first = build_arm(**common)
    facts = make_facts()
    static = tmp_path / "static"
    write_codeql(static / "candidate", first, base_facts=facts, arm_facts=facts)
    return build_arm(**common, static_dir=static)


def test_named_caller_and_upstream_are_tagged(tmp_path):
    payload = codeql_case(tmp_path)
    by = {(a["qname"], a["relation"]): a for a in payload["affected_symbols"]}
    caller = by[("pkg.model.caller", "caller")]
    assert caller["call_form"] == "named"
    assert caller["file"] == "pkg/model.py" and caller["role"] == "production_source"
    assert by[("pkg.model.top", "upstream_reachable")]["reached_through"] == "named_calls"
    assert payload["coverage"]["affected_by_role"] == {"production_source": 2}


CALLBACK_SRC = (
    "def f():\n    return 1\n\n"          # 1-2   edited
    "def run(cb):\n    return cb()\n\n"   # 4-5   calls f only through a parameter
    "def use():\n    return run(f)\n\n"   # 7-8
    "def top():\n    return use()\n"      # 10-11
)


def test_callback_caller_is_indirect_and_upstream_is_weak(tmp_path):
    payload = with_codeql(
        tmp_path, CALLBACK_SRC, CALLBACK_SRC.replace("return 1", "return 2"),
        lambda: [
            fact(FactKind.CALLS, "pkg.model.run", 5, "pkg.model.f", calldirection="inbound"),
            fact(FactKind.STATICALLY_REACHABLE_FROM, "pkg.model.f", 1, "pkg.model.top",
                 distance="3"),
        ],
    )
    by = {(a["qname"], a["relation"]): a for a in payload["affected_symbols"]}
    assert by[("pkg.model.run", "caller")]["call_form"] == "indirect"
    assert by[("pkg.model.top", "upstream_reachable")]["reached_through"] == \
        "indirect_calls_only"
    assert payload["coverage"]["affected_by_call_form"] == {
        "indirect": 1, "indirect_calls_only": 1,
    }


def test_test_callers_are_counted_separately(tmp_path):
    test_file = "pkg/tests/test_model.py"
    payload = with_codeql(
        tmp_path, BASE_SRC, ARM_SRC,
        lambda: [
            fact(FactKind.CALLS, "pkg.model.caller", 8, "pkg.model.f", calldirection="inbound"),
            Fact(kind=FactKind.CALLS,
                 subject=Symbol(qname="pkg.tests.test_model.test_f",
                                span=Span(file=test_file, start_line=4, end_line=4)),
                 object=Symbol(qname="pkg.model.f"), relation="calls",
                 attrs={"calldirection": "inbound"}, confidence="possible",
                 observations=(Observation(tool="codeql", tool_version="stub"),)),
        ],
        extra_files={test_file: "from pkg.model import f\n\n\ndef test_f():\n    assert f()\n"},
    )
    roles = {a["qname"]: a["role"] for a in payload["affected_symbols"]}
    assert roles == {"pkg.model.caller": "production_source",
                     "pkg.tests.test_model.test_f": "test"}
    assert payload["coverage"]["affected_by_role"] == {"production_source": 1, "test": 1}


@pytest.mark.parametrize("line, calltype, form", [
    ("        return Model(x)", "CallTypeClass", "named"),
    ("        super().__init__(x)", "CallTypeNormalMethod", "named"),
    ("        return documenter(x)", "CallTypeClass", "indirect"),
])
def test_constructor_call_forms(line, calltype, form):
    from scope_analysis.stage0 import _call_form
    assert _call_form("pkg.model.Model.__init__", calltype, line) == form


def test_dunder_protocol_call_is_implicit():
    from scope_analysis.stage0 import _call_form
    assert _call_form("pkg.model.V.__call__", "CallTypeClassInstanceCall",
                      "    validator(value)") == "implicit"


PROPERTY_SRC = (
    "class C:\n"
    "    limit = 1\n"
    "    @property\n"
    "    def v(self):\n"
    "        return self.limit\n"
    "\n"
    "def plain():\n"
    "    return 1\n"
)


def test_property_and_class_body_edits_report_untraced_attribute_users(tmp_path):
    arm = PROPERTY_SRC.replace("limit = 1", "limit = 2") \
        .replace("return self.limit", "return self.limit + 1") \
        .replace("    return 1\n", "    return 2\n")
    payload = with_codeql(tmp_path, PROPERTY_SRC, arm, lambda: [])
    gaps = [g for g in payload["coverage"]["gaps"]
            if g["kind"] == "attribute_users_not_traced"]
    assert sorted(g["edit"] for g in gaps) == ["class_body", "property_getter"]
    assert all(g["affected_found_by_calls"] == 0 for g in gaps)
    assert not any("plain" in g["stable_id"] for g in gaps)


def test_attribute_gap_only_when_codeql_ran(tmp_path):
    arm = PROPERTY_SRC.replace("return self.limit", "return self.limit + 1")
    payload = stage0(tmp_path, PROPERTY_SRC, arm)
    assert "attribute_users_not_traced" not in gap_kinds(payload)


def test_subclass_constructor_counts_as_named():
    from scope_analysis.stage0 import _call_form
    subclasses = {"Query": {"DeleteQuery", "UpdateQuery"}}
    assert _call_form("pkg.sql.Query.__init__", "CallTypeClass",
                      "        q = sql.DeleteQuery(model)", subclasses) == "named"
    assert _call_form("pkg.sql.Query.__init__", "CallTypeClass",
                      "        return type(value)(*values)", subclasses) == "indirect"


def test_subclass_names_follow_inheritance(tmp_path):
    from scope_analysis.stage0 import _subclass_names
    facts = extract(write_tree(tmp_path / "t", (
        "class Query:\n    pass\n"
        "class DeleteQuery(Query):\n    pass\n"
        "class FastDelete(DeleteQuery):\n    pass\n"
    )))
    assert _subclass_names(facts)["Query"] == {"DeleteQuery", "FastDelete"}


MULTILINE_LAMBDA = (
    "def conv(kind):\n"
    "    return (\n"
    "        lambda value: None\n"
    "        if value is None\n"
    "        else float(value)\n"
    "    )\n"
)


def test_multiline_lambda_body_is_hashable(tmp_path):
    result = LibCSTExtractor().run(write_tree(tmp_path / "t", MULTILINE_LAMBDA), PROFILE)
    assert not [g for g in result.gaps if "semantic body hash" in g.reason]
    [lam] = [f for f in result.facts if f.subject.qname.endswith("<lambda#1>")
             and f.kind is FactKind.DEFINES]
    assert lam.attrs["semantic_body_hash"] != "UNPARSEABLE"


def test_multiline_lambda_edit_is_a_precise_body_change(tmp_path):
    base = extract(write_tree(tmp_path / "base", MULTILINE_LAMBDA))
    arm = extract(write_tree(tmp_path / "arm", MULTILINE_LAMBDA.replace("float(value)",
                                                                        "int(value)")))
    lam = [c for c in compare_definitions(base, arm) if c.qname.endswith("<lambda#1>")]
    assert [(c.change, c.facets) for c in lam] == [("modified", ("body",))]


def test_single_line_lambda_hash_unchanged_by_parentheses():
    from static_analysis.extractors.naming import semantic_hash
    assert semantic_hash("x + 1") == semantic_hash("(x + 1)")
