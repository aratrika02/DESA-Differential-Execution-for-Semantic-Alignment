"""Stage 1A: issue cache, firewall, identifier mining, symbol index, retrieval."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from input.models import Profile
from scope_analysis.stage1 import firewall as fw
from scope_analysis.stage1.base import base_head, verify_base
from scope_analysis.stage1.identifiers import mine
from scope_analysis.stage1.issues import build_issue_cache, load_issue
from scope_analysis.stage1.retrieval import retrieve
from scope_analysis.stage1.schema import IssueRecord, RetrievalLimits
from scope_analysis.stage1.symbols import SymbolIndex
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.factset import FactSet

PROFILE = Profile(repo="ex/pkg", package_roots=["pkg"], hash_extensions=[".py"],
                  skip_dirs=["docs"])


def make_repo(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def index_for(root: Path) -> SymbolIndex:
    return SymbolIndex.from_facts(FactSet(LibCSTExtractor().run(root, PROFILE).facts))


def issue(text: str) -> IssueRecord:
    return IssueRecord(instance_id="ex__pkg-1", repo="ex/pkg", base_commit="abc1234",
                       problem_statement=text)


# ---- issue cache -----------------------------------------------------------

def test_issue_cache_keeps_only_issue_fields(tmp_path):
    dataset = tmp_path / "ds.jsonl"
    dataset.write_text(json.dumps({
        "instance_id": "a__b-1", "repo": "a/b", "base_commit": "abc1234",
        "problem_statement": "It breaks.", "patch": "diff --git SECRET",
        "test_patch": "SECRET", "hints_text": "SECRET",
    }) + "\n")
    out = tmp_path / "issues.jsonl"
    assert build_issue_cache(dataset, out) == 1
    assert "SECRET" not in out.read_text()
    assert load_issue("a__b-1", out).problem_statement == "It breaks."


# ---- firewall ----------------------------------------------------------------

def test_firewall_allows_base_and_refuses_patched_trees(tmp_path):
    root = tmp_path / "proj"
    make_repo(root, {
        "work/x__y-1/base/pkg/m.py": "A = 1\n",
        "work/x__y-1/gold/pkg/m.py": "A = 2\n",
        "work/x__y-1/input_manifest.json": "{}",
        "outputs/static/x__y-1/base/libcst_facts.json": "[]",
        "outputs/static/x__y-1/base/codeql_facts.json": "[]",
        "outputs/static/x__y-1/gold/codeql_facts.json": "[]",
        "cache/dataset/swe_bench_verified.jsonl": "",
    })
    with fw.Firewall(root, "x__y-1") as guard:
        (root / "work/x__y-1/base/pkg/m.py").read_text()
        (root / "outputs/static/x__y-1/base/libcst_facts.json").read_text()
        for forbidden in ("work/x__y-1/gold/pkg/m.py", "work/x__y-1/input_manifest.json",
                          "outputs/static/x__y-1/base/codeql_facts.json",
                          "outputs/static/x__y-1/gold/codeql_facts.json",
                          "cache/dataset/swe_bench_verified.jsonl"):
            with pytest.raises(fw.FirewallViolation):
                (root / forbidden).read_text()
        with pytest.raises(fw.FirewallViolation):
            list((root / "work/x__y-1/gold").iterdir())
    assert "work/x__y-1/base/pkg/m.py" in guard.report()["files_accessed"]
    (root / "work/x__y-1/gold/pkg/m.py").read_text()      # inactive again afterwards


def test_firewall_checks_subprocess_paths(tmp_path):
    import subprocess
    root = make_repo(tmp_path / "proj", {"work/x__y-1/gold/a.txt": "x"})
    with fw.Firewall(root, "x__y-1"):
        with pytest.raises(fw.FirewallViolation):
            subprocess.run(["cat", f"--file={root}/work/x__y-1/gold/a.txt"],
                           capture_output=True)


# ---- base verification ----------------------------------------------------------

def test_base_head_reads_worktree_head_without_git(tmp_path):
    project = tmp_path / "proj"
    gitdir = project / "cache/repos/pkg.git/worktrees/base1"
    gitdir.mkdir(parents=True)
    (gitdir / "HEAD").write_text("abc1234deadbeef\n")
    base = project / "work/x__y-1/base"
    base.mkdir(parents=True)
    (base / ".git").write_text("gitdir: /elsewhere/machine/cache/repos/pkg.git/worktrees/base1\n")
    assert base_head(base, project) == "abc1234deadbeef"
    assert verify_base(issue("x"), base, project)["status"] == "verified"


# ---- identifier mining ------------------------------------------------------------

def test_mining_kinds_and_aliases():
    text = (
        "`QuerySet.alias` breaks; see `:private-members:` and `_create_unique_sql`.\n"
        "```python\nimport xarray as xr\nxr.where(cond, 1, 0, keep_attrs=True)\n```\n"
        '  File "/usr/lib/pkg/core.py", line 10, in compute_total\n'
        "    total = helper(values) + 1\n"
        "ValueError: bad\nSee https://docs.example.com/x.y for details, i.e. later.\n"
        "This is passed to Columns when a string is expected.\n"
    )
    found = {i.text: i for i in mine(text).identifiers}
    assert "backtick" in found["QuerySet.alias"].kinds
    assert found["private-members"].kinds == ["option"]
    assert found["_create_unique_sql"].strength == "strong"
    assert "traceback_frame" in found["compute_total"].kinds
    assert "keyword_argument" in found["keep_attrs"].kinds
    assert "exception" in found["ValueError"].kinds
    assert "capitalized" in found["Columns"].kinds
    assert not any("example.com" in t or t == "i.e" for t in found)
    m = mine(text)
    assert m.aliases == {"xr": "xarray"}
    assert "total = helper(values) + 1" in m.source_lines


def test_from_import_does_not_cross_lines():
    m = mine("from django.db import models\nclass Toy(models.Model):\n    pass\n")
    assert m.aliases == {"models": "django.db.models"}


# ---- retrieval on synthetic repositories ----------------------------------------------

SOURCE = {
    "pkg/__init__.py": "",
    "pkg/query.py": (
        "class QuerySet:\n"
        "    @property\n"
        "    def query(self):\n"
        "        return self._query\n"
        "    @query.setter\n"
        "    def query(self, value):\n"
        "        self._query = value\n"
        "    def alias(self, **kw):\n"
        "        return self\n"
        "\n"
        "def where(cond, x, y, keep_attrs=None):\n"
        "    if keep_attrs is True:\n"
        "        keep_attrs = lambda attrs, context: attrs[1]\n"
        "    return cond\n"
    ),
    "pkg/lookups.py": (
        "class Lookup:\n"
        "    def prep(self):\n"
        "        return 1\n"
        "class In(Lookup):\n"
        "    lookup_name = 'in'\n"
        "    def prep(self):\n"
        "        return 2\n"
    ),
    "pkg/options.py": (
        "class ClassDocumenter:\n"
        "    option_spec = {'private-members': bool, 'members': list}\n"
    ),
    "pkg/tests/test_query.py": "def test_alias():\n    return 'alias'\n",
}


@pytest.fixture
def repo(tmp_path):
    root = make_repo(tmp_path / "base", SOURCE)
    return root, index_for(root)


def ranked(retrieval):
    return [c.qname for c in retrieval.candidates]


def test_exact_dotted_name_resolves_definitely(repo):
    root, index = repo
    r = retrieve(issue("`QuerySet.alias()` is broken."), index=index, base_root=root, profile=PROFILE)
    top = r.candidates[0]
    assert top.qname == "pkg.query.QuerySet.alias"
    assert any(reason.signal == "exact_qname" for reason in top.reasons)


def test_traceback_source_line_finds_lambda_and_enclosing_function(repo):
    root, index = repo
    text = "Fails:\n```\n-> 1812     keep_attrs = lambda attrs, context: attrs[1]\n```\n"
    r = retrieve(issue(text), index=index, base_root=root, profile=PROFILE)
    names = ranked(r)
    assert "pkg.query.where" in names and "pkg.query.where.<lambda#1>" in names


def test_variable_named_after_class_qualifies_property(repo):
    root, index = repo
    r = retrieve(issue("Assigning queryset.query loses state."), index=index,
                 base_root=root, profile=PROFILE)
    roles = {c.role for c in r.candidates if c.qname == "pkg.query.QuerySet.query"}
    assert roles == {"property_getter", "property_setter"}


def test_option_name_finds_class_level_configuration(repo):
    root, index = repo
    r = retrieve(issue("Support arguments for `:private-members:`."), index=index,
                 base_root=root, profile=PROFILE)
    assert r.candidates[0].qname == "pkg.options.ClassDocumenter"
    assert r.candidates[0].reasons[0].signal == "string_literal"


def test_double_underscore_lookup_finds_registering_class_and_methods(repo):
    root, index = repo
    r = retrieve(issue("Filtering with field__in fails."), index=index, base_root=root,
                 profile=PROFILE)
    names = ranked(r)
    assert "pkg.lookups.In" in names
    assert "pkg.lookups.In.prep" in names          # its methods become choosable


def test_tests_in_package_are_excluded(repo):
    root, index = repo
    r = retrieve(issue("`test_alias` and `alias` misbehave."), index=index, base_root=root,
                 profile=PROFILE)
    assert not any("tests" in c.file for c in r.candidates)
    assert r.stats["test_symbols_excluded"] >= 1


def test_unknown_names_are_unresolved_not_guessed(repo):
    root, index = repo
    r = retrieve(issue("`frobnicate_widgets` crashes."), index=index, base_root=root,
                 profile=PROFILE)
    ident = next(i for i in r.identifiers if i.text == "frobnicate_widgets")
    assert ident.resolution == "unresolved" and r.candidates == []


def test_ambiguous_names_are_capped(tmp_path):
    files = {"pkg/__init__.py": ""}
    for n in range(20):
        files[f"pkg/m{n}.py"] = "def run():\n    return 1\n"
    root = make_repo(tmp_path / "amb", files)
    r = retrieve(issue("Calling `run` fails."), index=index_for(root), base_root=root,
                 profile=PROFILE, limits=RetrievalLimits(max_matches_per_identifier=12))
    assert next(i for i in r.identifiers if i.text == "run").resolution == "ambiguous"
    assert r.candidates == []


def test_retrieval_is_deterministic(repo):
    root, index = repo
    text = "`QuerySet.alias` and queryset.query and `:private-members:` fail."
    a = retrieve(issue(text), index=index, base_root=root, profile=PROFILE)
    b = retrieve(issue(text), index=index_for(root), base_root=root, profile=PROFILE)
    assert a.model_dump() == b.model_dump()


def test_acronym_led_class_names_are_mined():
    found = {i.text: i for i in mine("URLValidator tests fail; HTTPResponse too. Not URL or OK.").identifiers}
    assert "camel_case" in found["URLValidator"].kinds
    assert "camel_case" in found["HTTPResponse"].kinds
    assert "URL" not in found and "OK" not in found


def test_named_exception_is_not_expanded_into_members(tmp_path):
    root = make_repo(tmp_path / "exc", {
        "pkg/__init__.py": "",
        "pkg/errors.py": "class BadThingError(Exception):\n    def __init__(self):\n        pass\n",
    })
    r = retrieve(issue("It raises BadThingError."), index=index_for(root), base_root=root,
                 profile=PROFILE)
    assert [c.qname for c in r.candidates] == ["pkg.errors.BadThingError"]


def test_issue_seeded_relations_add_bounded_labelled_candidates(repo):
    root, index = repo
    calls = []

    def provider(seeds):
        calls.append(sorted(s.qname for s in seeds))
        return ([("pkg.lookups.Lookup.prep", "caller", "pkg.query.QuerySet.alias", 1),
                 ("pkg.query.where", "upstream", "pkg.query.QuerySet.alias", 2),
                 ("pkg.nowhere.thing", "caller", "pkg.query.QuerySet.alias", 1)], "available")

    r = retrieve(issue("`QuerySet.alias()` is broken."), index=index, base_root=root,
                 profile=PROFILE, relations=provider)
    assert calls == [["pkg.query.QuerySet.alias"]]          # seeded from the issue's symbols
    by_name = {c.qname: c for c in r.candidates}
    assert by_name["pkg.lookups.Lookup.prep"].reasons[0].signal == "codeql_caller"
    assert by_name["pkg.query.where"].reasons[0].weight == 0.3     # 0.6 / distance 2
    assert r.codeql_status == "available"
    assert by_name["pkg.query.QuerySet.alias"].score > by_name["pkg.lookups.Lookup.prep"].score


def test_codeql_unavailable_is_recorded_not_fatal(repo, tmp_path):
    from scope_analysis.stage1.codeql import make_provider
    root, index = repo
    facts = FactSet(LibCSTExtractor().run(root, PROFILE).facts)
    provider = make_provider(base_root=root, facts=facts, profile=PROFILE,
                             out_dir=tmp_path / "out", binary="/nonexistent/codeql")
    r = retrieve(issue("`QuerySet.alias()` is broken."), index=index, base_root=root,
                 profile=PROFILE, relations=provider)
    assert r.codeql_status == "unavailable"
    meta = json.loads((tmp_path / "out/issue_base/codeql_meta.json").read_text())
    assert meta["origin"].startswith("issue-derived") and meta["seeds"] == ["pkg.query.QuerySet.alias"]


# ---- title, variable-class hints, example declarations, noise caps -------------

DJANGO_LIKE = {
    "pkg/__init__.py": "",
    "pkg/db/__init__.py": "",
    "pkg/db/query.py": (
        "class ValuesIterable:\n"
        "    pass\n"
        "\n"
        "class QuerySet:\n"
        "    def values(self, *fields):\n"
        "        clone = self._values(*fields)\n"
        "        clone._iterable_class = ValuesIterable\n"
        "        return clone\n"
        "    def _values(self, *fields):\n"
        "        return self\n"
        "    @property\n"
        "    def query(self):\n"
        "        return self._query\n"
        "    @query.setter\n"
        "    def query(self, value):\n"
        "        self._query = value\n"
    ),
    "pkg/db/other.py": (
        "class Row:\n"
        "    def values(self):\n"
        "        return []\n"
        "class Dict:\n"
        "    def values(self):\n"
        "        return []\n"
        "class Form:\n"
        "    def values(self):\n"
        "        return []\n"
        "class CharField:\n"
        "    def clean(self):\n"
        "        return 1\n"
        "def db():\n"
        "    return 1\n"
    ),
}
DJANGO_ISSUE = (
    "Queryset with values() crashes when recreated from a pickled query.\n"
    "I pickle query objects (queryset.query) and assign them back.\n"
    "from pkg.db import models\n"
    "class Toy(models.Model):\n"
    "\tname = models.CharField(max_length=16)\n"
    "prices = Toy.objects.values('name')\n"
)


@pytest.fixture
def django_like(tmp_path):
    root = make_repo(tmp_path / "dj", DJANGO_LIKE)
    return root, index_for(root)


def _reasons(retrieval, suffix):
    out = {}
    for cand in retrieval.candidates:
        if cand.qname.endswith(suffix):
            out[cand.role] = {r.signal: r for r in cand.reasons}
    return out


def test_title_and_variable_class_hint_pick_the_right_values(django_like):
    root, index = django_like
    r = retrieve(issue(DJANGO_ISSUE), index=index, base_root=root, profile=PROFILE)
    values = next(c for c in r.candidates if c.qname == "pkg.db.query.QuerySet.values")
    signals = {x.signal: x for x in values.reasons}
    assert "in_title" in signals and "variable_class_hint" in signals
    assert "`queryset`" in signals["variable_class_hint"].detail
    # `values` has four definitions; the QuerySet hint narrows it to the right one
    assert not any(c.qname.endswith((".Row.values", ".Dict.values", ".Form.values"))
                   for c in r.candidates)


def test_strong_candidate_references_are_added(django_like):
    root, index = django_like
    r = retrieve(issue(DJANGO_ISSUE), index=index, base_root=root, profile=PROFILE)
    by_name = {c.qname: c for c in r.candidates}
    for name in ("pkg.db.query.QuerySet._values", "pkg.db.query.ValuesIterable"):
        signals = {x.signal: x for x in by_name[name].reasons}
        assert signals["structural_reference"].detail == "used by QuerySet.values"


def test_example_field_declarations_are_halved_and_not_context():
    text = DJANGO_ISSUE
    found = {i.text: i for i in mine(text).identifiers}
    assert found["CharField"].example_definition_only
    assert found["models.CharField"].example_definition_only
    assert not found["values"].example_definition_only       # also in the title
    assert not found["models.Model"].example_definition_only  # class header, not a field


def test_example_halving_applies_to_weights(django_like):
    root, index = django_like
    r = retrieve(issue(DJANGO_ISSUE), index=index, base_root=root, profile=PROFILE)
    char = next(c for c in r.candidates if c.qname.endswith(".CharField"))
    assert all("halved" in x.detail for x in char.reasons if x.signal == "name_match")
    # CharField is not a context class, so its small-class members are not expanded
    assert not any(c.qname.endswith("CharField.clean") for c in r.candidates)


def test_package_paths_are_not_resolved_to_members(django_like):
    root, index = django_like
    r = retrieve(issue("Importing `pkg.db` fails.\n"), index=index, base_root=root,
                 profile=PROFILE)
    ident = next(i for i in r.identifiers if i.text == "pkg.db")
    assert ident.matches == []
    assert not any(c.qname == "pkg.db.other.db" for c in r.candidates)


def test_dunder_overrides_are_capped_outside_context_classes(tmp_path):
    files = {"pkg/__init__.py": "", "pkg/base.py": (
        "class Model:\n"
        "    def __str__(self):\n"
        "        return '%s object (%s)' % (self.__class__.__name__, self.pk)\n")}
    for n in range(8):
        files[f"pkg/m{n}.py"] = (f"from pkg.base import Model\nclass M{n}(Model):\n"
                                 f"    def __str__(self):\n        return 'm{n}'\n")
    root = make_repo(tmp_path / "d", files)
    text = ('Traceback (most recent call last):\n'
            '  File "/x/pkg/base.py", line 3, in __str__\n'
            "    return '%s object (%s)' % (self.__class__.__name__, self.pk)\n"
            "AttributeError: boom\n")
    r = retrieve(issue(text), index=index_for(root), base_root=root, profile=PROFILE)
    overrides = [c for c in r.candidates
                 if any(x.signal == "structural_override" for x in c.reasons)]
    assert len(overrides) == 2


def test_traceback_frame_is_pinned_by_file_name_and_source_line(tmp_path):
    body = "".join(f"class F{n}(Base):\n    def prep(self, value):\n        return str(value)\n"
                   for n in range(15))
    files = {"pkg/__init__.py": "", "pkg/fields.py": (
        "class Base:\n    def prep(self, value):\n        return value\n"
        + body
        + "class IntF(Base):\n    def prep(self, value):\n        value = super().prep(value)\n"
          "        return int(value)\n")}
    root = make_repo(tmp_path / "tb", files)
    text = ('Traceback (most recent call last):\n'
            '  File "/home/u/venv/src/pkg/pkg/fields.py", line 968, in prep\n'
            "    return int(value)\n"
            "TypeError: int() argument must be a string\n")
    r = retrieve(issue(text), index=index_for(root), base_root=root, profile=PROFILE,
                 limits=RetrievalLimits(max_matches_per_identifier=8))
    frames = [c for c in r.candidates if any(x.signal == "traceback_frame" for x in c.reasons)]
    assert [c.qname for c in frames] == ["pkg.fields.IntF.prep"]
    assert next(i for i in r.identifiers if i.text == "prep" and "traceback_frame" in i.kinds
                ).resolution == "resolved"


def test_frame_in_a_file_outside_the_repository_is_ignored(tmp_path):
    root = make_repo(tmp_path / "out", {"pkg/__init__.py": "",
                                         "pkg/m.py": "def test_bug():\n    return 1\n"})
    text = ('Traceback (most recent call last):\n'
            '  File "/home/u/project/tests/test_bug.py", line 3, in test_bug\n'
            "    run_it(x)\n")
    r = retrieve(issue(text), index=index_for(root), base_root=root, profile=PROFILE)
    assert not any(x.signal == "traceback_frame" and "frame in" in x.detail
                   for c in r.candidates for x in c.reasons)


# ---- callees by unique name, parent classes, inherited methods -----------------

def test_strong_candidate_callee_with_a_unique_name_is_retrieved(tmp_path):
    root = make_repo(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/q.py": "class Query:\n    def set_empty(self):\n        self.empty = True\n"
                    "    def clear(self):\n        pass\n",
        "pkg/qs.py": "class QuerySet:\n    def none(self):\n        clone = self._chain()\n"
                     "        clone.query.set_empty()\n        clone.query.clear()\n"
                     "        return clone\n    def _chain(self):\n        return self\n",
    })
    r = retrieve(issue("QuerySet.none() on a union returns everything"),
                 index=index_for(root), base_root=root, profile=PROFILE)
    found = {c.qname: {x.signal for x in c.reasons} for c in r.candidates}
    assert "structural_reference" in found["pkg.q.Query.set_empty"]
    assert "pkg.q.Query.clear" not in found            # generic name: not pinned


def test_named_class_brings_its_parents_and_the_inherited_method_the_issue_uses(tmp_path):
    root = make_repo(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/ops.py": "class ModelOperation:\n    def reduce(self, op):\n        return False\n"
                      "    def describe(self):\n        return ''\n"
                      "class ModelOptionOperation(ModelOperation):\n"
                      "    def reduce(self, op):\n        return super().reduce(op)\n"
                      "class AlterTogetherOptionOperation(ModelOptionOperation):\n"
                      "    def __init__(self, name):\n        self.name = name\n"
                      "class AlterUniqueTogether(AlterTogetherOptionOperation):\n"
                      "    option_name = 'unique_together'\n",
    })
    r = retrieve(issue("AlterUniqueTogether operations can be reduced to one"),
                 index=index_for(root), base_root=root, profile=PROFILE)
    found = {c.qname: {x.signal for x in c.reasons} for c in r.candidates}
    assert "structural_parent" in found["pkg.ops.AlterTogetherOptionOperation"]
    assert "structural_parent" in found["pkg.ops.ModelOperation"]
    # the reduce it runs, and the one that reduce reaches through super()
    assert "structural_inherited" in found["pkg.ops.ModelOptionOperation.reduce"]
    assert "structural_inherited" in found["pkg.ops.ModelOperation.reduce"]
    # an inherited helper the issue never mentions is not added this way
    assert "structural_inherited" not in found.get("pkg.ops.ModelOperation.describe", set())
