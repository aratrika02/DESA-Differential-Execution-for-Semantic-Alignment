"""Gates for Stage 4 -- the LibCST extractor.

The two that matter most:

  * a comment-only edit must move source_body_hash and NOT semantic_body_hash
  * Q2 must work when both patches land in the same FILE (django-14434)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from input.models import Profile
from static_analysis.extractors.cst import LibCSTExtractor
from static_analysis.extractors.naming import (
    condition_operators,
    module_qname,
    normalise_condition,
    semantic_hash,
    source_hash,
)
from static_analysis.extractors.patch_facts import file_facts
from static_analysis.factset import FactSet
from static_analysis.schema import FactKind


@pytest.fixture
def profile() -> Profile:
    return Profile(repo="t/mypkg", package_roots=["mypkg"], hash_extensions=[".py"])


@pytest.fixture
def extract(tmp_path, profile):
    """Write a module and return its FactSet."""
    counter = {"n": 0}

    def run(source: str, filename: str = "core.py") -> FactSet:
        counter["n"] += 1
        root = tmp_path / f"tree{counter['n']}"
        package = root / "mypkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / filename).write_text(source)
        return FactSet(LibCSTExtractor().run(root, profile).facts)

    return run


def defines(facts: FactSet) -> dict[str, dict]:
    return {f.subject.qname: f.attrs for f in facts.of_kind(FactKind.DEFINES)}


# ==========================================================================
# qualified names
# ==========================================================================

def test_module_qname_from_path():
    assert module_qname("django/db/models/query.py") == "django.db.models.query"
    assert module_qname("django/db/__init__.py") == "django.db"
    assert module_qname("setup.py") == "setup"


def test_nested_definitions_get_full_names(extract):
    facts = extract("class A:\n    def m(self):\n        def inner():\n            pass\n")
    assert set(defines(facts)) == {
        "mypkg.core.A", "mypkg.core.A.m", "mypkg.core.A.m.inner",
    }


# ==========================================================================
# THE TWO BODY HASHES
# ==========================================================================

CODE = "def f(x):\n    if x > 0:\n        return x * 2\n    return 0\n"


def test_comment_moves_source_hash_only():
    """The gold-comment intent leak, detectable.

    Gold patches often carry a comment explaining the fix. One hash cannot
    tell that from a logic change. Two can.
    """
    commented = CODE.replace("def f(x):\n", "def f(x):\n    # Restore the projection.\n")
    assert semantic_hash(CODE) == semantic_hash(commented)
    assert source_hash(CODE) != source_hash(commented)


def test_docstring_moves_source_hash_only():
    documented = CODE.replace("def f(x):\n", 'def f(x):\n    """Doc."""\n')
    assert semantic_hash(CODE) == semantic_hash(documented)
    assert source_hash(CODE) != source_hash(documented)


def test_reformatting_moves_source_hash_only():
    reformatted = "def f(x):\n    if x>0:\n        return x*2\n    return 0\n"
    assert semantic_hash(CODE) == semantic_hash(reformatted)


def test_real_change_moves_both():
    narrowed = CODE.replace("x > 0", "x >= 0")
    assert semantic_hash(CODE) != semantic_hash(narrowed)
    assert source_hash(CODE) != source_hash(narrowed)


def test_hashes_ignore_where_the_code_sits():
    """A patch inserting lines above must not change a function's hashes."""
    assert semantic_hash(CODE) == semantic_hash("\n\n\n" + CODE)


def test_class_header_comment_does_not_break_semantic_hash(extract):
    """LibCST attaches a class-header comment to the rendered body.

    Sphinx's ``ClassDocumenter`` uses this exact ``# type: ignore`` shape.
    The comment may render at column zero while the body remains indented;
    it must not force the semantic hash to ``UNPARSEABLE``.
    """
    before = defines(extract(
        "class C:  # type: ignore\n"
        "    value = 1\n"
    ))["mypkg.core.C"]["semantic_body_hash"]
    after = defines(extract(
        "class C:  # type: ignore\n"
        "    value = 2\n"
    ))["mypkg.core.C"]["semantic_body_hash"]
    assert before != "UNPARSEABLE"
    assert after != "UNPARSEABLE"
    assert before != after


def test_multiline_string_content_at_column_zero_does_not_break_semantic_hash():
    """Dedenting must not mistake string contents for executable indentation."""
    body = (
        '    message = """\n'
        'text intentionally starts at column zero\n'
        '"""\n'
        '    return message\n'
    )
    assert semantic_hash(body) is not None


def test_unparseable_body_is_marked_not_silently_equal(extract):
    """Two different broken bodies must not hash the same."""
    assert semantic_hash("def f(:\n  pass") is None


def test_semantic_hash_failure_emits_a_degraded_gap(tmp_path, profile, monkeypatch):
    root = tmp_path / "tree"
    package = root / "mypkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "core.py").write_text("def f():\n    return 1\n")
    monkeypatch.setattr("static_analysis.extractors.cst.semantic_hash", lambda body: None)

    result = LibCSTExtractor().run(root, profile)

    gap = next(g for g in result.gaps if g.scope == "mypkg.core.f")
    assert gap.kinds == (FactKind.DEFINES,)
    assert gap.severity == "degraded"
    assert "source hash remains available" in gap.reason


# ==========================================================================
# Q2 -- same file, different functions (the django-14434 shape)
# ==========================================================================

BASE = (
    "class Editor:\n"
    "    def _create_unique_sql(self, model, fields):\n"
    "        table = Table(model._meta.db_table)\n"
    "        return self._index_columns(table, fields)\n"
    "\n"
    "    def _index_columns(self, table, columns):\n"
    "        return Columns(table, columns)\n"
)


def test_same_file_different_functions_are_distinguishable(extract):
    """django-14434: both patches land in schema.py.

    File-level comparison cannot separate them. Symbol-level can.
    """
    gold = BASE.replace("table = Table(model._meta.db_table)",
                        "table = model._meta.db_table")
    candidate = BASE.replace(
        "        return Columns(table, columns)\n",
        "        if isinstance(table, Table):\n"
        "            table = table.table\n"
        "        return Columns(table, columns)\n")

    base_hashes = {q: a["semantic_body_hash"] for q, a in defines(extract(BASE)).items()}

    def changed(source):
        return {q for q, a in defines(extract(source)).items()
                if base_hashes.get(q) != a["semantic_body_hash"]}

    gold_changed, cand_changed = changed(gold), changed(candidate)
    assert "mypkg.core.Editor._create_unique_sql" in gold_changed
    assert "mypkg.core.Editor._index_columns" in cand_changed
    assert "mypkg.core.Editor._index_columns" not in gold_changed
    assert "mypkg.core.Editor._create_unique_sql" not in cand_changed


def test_enclosing_class_changes_when_a_method_does(extract):
    """Expected. The CLI reports innermost symbols so this does not dominate."""
    changed = BASE.replace("return Columns(table, columns)", "return None")
    before = defines(extract(BASE))
    after = defines(extract(changed))
    assert before["mypkg.core.Editor"]["semantic_body_hash"] != \
           after["mypkg.core.Editor"]["semantic_body_hash"]


# ==========================================================================
# fact kinds
# ==========================================================================

def test_branches_attach_to_the_enclosing_function(extract):
    facts = extract("class A:\n    def m(self, x):\n        if x > 0:\n            pass\n")
    branch = next(iter(facts.of_kind(FactKind.BRANCHES_ON)))
    assert branch.subject.qname == "mypkg.core.A.m"
    assert branch.attrs["condition"] == "x>0"
    assert branch.attrs["operators"] == ">"


def test_operator_narrowing_is_visible(extract):
    """`>` becoming `>=` is a classic drift shape."""
    before = next(iter(extract("def f(x):\n    if x > 0:\n        pass\n")
                       .of_kind(FactKind.BRANCHES_ON)))
    after = next(iter(extract("def f(x):\n    if x >= 0:\n        pass\n")
                      .of_kind(FactKind.BRANCHES_ON)))
    assert before.attrs["operators"] == ">"
    assert after.attrs["operators"] == ">="
    assert before.identity() != after.identity()


def test_condition_formatting_is_normalised():
    assert normalise_condition("x>0") == normalise_condition("x > 0")
    assert normalise_condition("a  ==  b") == normalise_condition("a==b")


def test_operators_extracted_from_compound_conditions():
    assert condition_operators("x >= 0 and y < 3") == "<,>="
    assert condition_operators("v is None") == "is"


def test_raises_and_catches(extract):
    facts = extract(
        "def f():\n"
        "    try:\n"
        "        raise ValueError('x')\n"
        "    except (TypeError, KeyError):\n"
        "        pass\n"
        "    except:\n"
        "        raise\n"
    )
    raises = {f.attrs["exception"] for f in facts.of_kind(FactKind.RAISES)}
    assert raises == {"ValueError", "re-raise"}
    caught = {f.attrs["caught"] for f in facts.of_kind(FactKind.CATCHES)}
    assert caught == {"(TypeError, KeyError)", "BARE"}
    bare = [f for f in facts.of_kind(FactKind.CATCHES) if f.attrs["is_bare"] == "true"]
    assert len(bare) == 1


def test_signature_change_is_a_difference(extract):
    before = defines(extract("def f(a, b=1):\n    pass\n"))["mypkg.core.f"]
    after = defines(extract("def f(a, b=2):\n    pass\n"))["mypkg.core.f"]
    assert before["defaults"] != after["defaults"]


def test_structure_facts_are_definite_not_possible(extract):
    """Syntax is not a guess."""
    assert all(f.confidence == "definite" for f in extract(CODE))


# ==========================================================================
# robustness -- one bad file must not lose the rest
# ==========================================================================

def test_broken_file_becomes_a_gap_and_the_run_continues(tmp_path, profile):
    package = tmp_path / "mypkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "good.py").write_text("def f():\n    pass\n")
    (package / "broken.py").write_text("def f(:\n    this is not python\n")

    result = LibCSTExtractor().run(tmp_path, profile)
    assert any(f.subject.qname == "mypkg.good.f" for f in result.facts)
    assert result.files_failed == 1
    gap = next(g for g in result.gaps if g.scope == "mypkg/broken.py")
    assert gap.severity == "absent"


def test_compiled_sources_become_absent_gaps(tmp_path):
    """scikit-learn / astropy: evidence chains END at a .pyx, not degrade."""
    cython_profile = Profile(
        repo="t/mypkg", package_roots=["mypkg"],
        hash_extensions=[".py", ".pyx"], opaque_extensions=[".pyx"],
    )
    package = tmp_path / "mypkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "fast.pyx").write_text("def fast(x): return x\n")

    result = LibCSTExtractor().run(tmp_path, cython_profile)
    gap = next(g for g in result.gaps if g.scope.endswith(".pyx"))
    assert gap.severity == "absent"
    assert "evidence chains end here" in gap.reason


def test_capabilities_are_partial_when_compiled_code_exists():
    extractor = LibCSTExtractor()
    plain = Profile(repo="a/b", package_roots=["b"], hash_extensions=[".py"])
    compiled = Profile(repo="a/b", package_roots=["b"],
                       hash_extensions=[".py", ".pyx"], opaque_extensions=[".pyx"])
    assert extractor.capabilities(plain)[FactKind.DEFINES] == "full"
    assert extractor.capabilities(compiled)[FactKind.DEFINES] == "partial"


# ==========================================================================
# determinism -- Stage 5's null test depends on this
# ==========================================================================

def test_same_source_same_output(extract):
    assert extract(BASE).to_json() == extract(BASE).to_json()


def test_output_does_not_depend_on_where_the_tree_sits(tmp_path, profile):
    outputs = []
    for name in ("shallow", "a/b/c/deep"):
        root = tmp_path / name
        package = root / "mypkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "core.py").write_text(BASE)
        outputs.append(FactSet(LibCSTExtractor().run(root, profile).facts).to_json())
    assert outputs[0] == outputs[1]


# ==========================================================================
# file-level facts -- the astropy reproduce.py case
# ==========================================================================

def test_stray_script_is_detected():
    """astropy-14995: candidate left reproduce.py at the repo root."""
    base = {"astropy/nddata/mixins/ndarithmetic.py"}
    candidate = base | {"reproduce.py"}
    facts = file_facts(base, candidate)
    assert len(facts) == 1
    assert facts[0].kind == FactKind.ADDS_FILE
    assert facts[0].subject.qname == "reproduce.py"
    assert facts[0].attrs["at_repo_root"] == "true"
    assert facts[0].confidence == "definite"


def test_gold_adding_nothing_yields_no_facts():
    files = {"astropy/nddata/mixins/ndarithmetic.py"}
    assert file_facts(files, files) == []


def test_removed_file_detected():
    facts = file_facts({"a.py", "b.py"}, {"a.py"})
    assert facts[0].kind == FactKind.REMOVES_FILE
    assert facts[0].subject.qname == "b.py"


# ==========================================================================
# REGRESSION: a profile that matches nothing must not look like a clean run
# ==========================================================================

def test_zero_files_is_reported_not_silently_successful(tmp_path):
    """Found on psf/requests, whose package moved to src/requests.

    package_roots=[requests] matched nothing, and the extractor returned
    0 facts, 0 gaps and reported success. Exactly the silent failure this
    layer exists to prevent.
    """
    wrong = Profile(repo="psf/requests", package_roots=["requests"],
                    hash_extensions=[".py"])
    (tmp_path / "src" / "requests").mkdir(parents=True)
    (tmp_path / "src" / "requests" / "api.py").write_text("def get(url):\n    pass\n")

    result = LibCSTExtractor().run(tmp_path, wrong)
    assert result.facts == []
    assert len(result.gaps) == 1
    gap = result.gaps[0]
    assert gap.severity == "absent"
    assert "package_roots" in gap.reason
    assert "do not exist" in gap.reason


def test_src_layout_gives_importable_names(tmp_path):
    """`src/requests/api.py` must name `requests.api`, not `src.requests.api`."""
    profile = Profile(repo="psf/requests",
                      package_roots=["requests", "src/requests"],
                      hash_extensions=[".py"])
    package = tmp_path / "src" / "requests"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "api.py").write_text("def get(url):\n    pass\n")

    facts = FactSet(LibCSTExtractor().run(tmp_path, profile).facts)
    names = set(defines(facts))
    assert "requests.api.get" in names
    assert not any(n.startswith("src.") for n in names)
    # the span still records where the file really is
    span = next(iter(facts)).subject.span
    assert span.file.startswith("src/requests/")


def test_flat_layout_is_unaffected(tmp_path):
    profile = Profile(repo="psf/requests",
                      package_roots=["requests", "src/requests"],
                      hash_extensions=[".py"])
    package = tmp_path / "requests"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "api.py").write_text("def get(url):\n    pass\n")
    facts = FactSet(LibCSTExtractor().run(tmp_path, profile).facts)
    assert "requests.api.get" in set(defines(facts))


# ==========================================================================
# COMMENTS AND DOCSTRINGS -- patch-scoped claimed intent
# ==========================================================================

from static_analysis.extractors.comments import (
    find_comments, find_docstrings, owner_of, patch_documents,
)

BASE_SRC = (
    'class Editor:\n'
    '    def _index_columns(self, table, columns):\n'
    '        """Return the column list."""\n'
    '        return Columns(table, columns)\n'
    '\n'
    '    def other(self):\n'
    '        # unrelated pre-existing comment\n'
    '        return 1\n'
)

CAND_SRC = BASE_SRC.replace(
    '        return Columns(table, columns)\n',
    '        # If table is a Table instance, use its table name\n'
    '        name = table.table if isinstance(table, Table) else table\n'
    '        return Columns(name, columns)\n'
)


@pytest.fixture
def two_trees(tmp_path):
    """Write base and arm copies, return (base_root, arm_root)."""
    def build(name, source):
        root = tmp_path / name
        package = root / "mypkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "schema.py").write_text(source)
        return root
    return build("base", BASE_SRC), build("arm", CAND_SRC)


def _spans(root, profile):
    result = LibCSTExtractor().run(root, profile)
    return result.spans_by_file, result.module_by_file


def test_candidate_reasoning_is_captured(two_trees, profile):
    """astropy-14995's candidate wrote exactly this kind of comment."""
    base_root, arm_root = two_trees
    spans, modules = _spans(arm_root, profile)
    docs = patch_documents(
        arm_root, base_root, ["mypkg/schema.py"],
        {"mypkg.schema.Editor._index_columns"}, spans, modules,
    )
    added = [d for d in docs if d.attrs["status"] == "added"]
    assert [d.attrs["text"] for d in added] == [
        "If table is a Table instance, use its table name"
    ]


def test_unchanged_symbols_contribute_nothing(two_trees, profile):
    """The comment in `other()` is noise -- the patch did not touch it."""
    base_root, arm_root = two_trees
    spans, modules = _spans(arm_root, profile)
    docs = patch_documents(
        arm_root, base_root, ["mypkg/schema.py"],
        {"mypkg.schema.Editor._index_columns"}, spans, modules,
    )
    assert not any("unrelated" in d.attrs["text"] for d in docs)


def test_pre_existing_is_excluded_by_default(two_trees, profile):
    """What the author was reading is not what the author wrote."""
    base_root, arm_root = two_trees
    spans, modules = _spans(arm_root, profile)
    docs = patch_documents(arm_root, base_root, ["mypkg/schema.py"],
                           {"mypkg.schema.Editor._index_columns"}, spans, modules)
    assert all(d.attrs["status"] != "pre_existing" for d in docs)


def test_pre_existing_available_on_request(two_trees, profile):
    base_root, arm_root = two_trees
    spans, modules = _spans(arm_root, profile)
    docs = patch_documents(arm_root, base_root, ["mypkg/schema.py"],
                           {"mypkg.schema.Editor._index_columns"}, spans, modules,
                           include_pre_existing=True)
    doc = next(d for d in docs if d.attrs["doc_type"] == "docstring")
    assert doc.attrs["status"] == "pre_existing"


def test_deleted_comment_is_captured(tmp_path, profile):
    """Removing an explanation is meaningful too."""
    with_comment = BASE_SRC.replace(
        '        return Columns(table, columns)\n',
        '        # historic workaround, see #1234\n'
        '        return Columns(table, columns)\n')
    stripped = BASE_SRC.replace(
        '        return Columns(table, columns)\n',
        '        return Columns(table, columns, quote=True)\n')

    def build(name, source):
        root = tmp_path / name
        package = root / "mypkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "schema.py").write_text(source)
        return root

    base_root, arm_root = build("b", with_comment), build("a", stripped)
    spans, modules = _spans(arm_root, profile)
    docs = patch_documents(arm_root, base_root, ["mypkg/schema.py"],
                           {"mypkg.schema.Editor._index_columns"}, spans, modules)
    removed = [d for d in docs if d.attrs["status"] == "removed"]
    assert "historic workaround, see #1234" in [d.attrs["text"] for d in removed]


def test_a_hash_in_a_string_is_not_a_comment():
    """Why we tokenise instead of reading `+` lines out of the diff."""
    comments = find_comments('error_template = "# not a comment"\n')
    assert comments == []


def test_inline_and_standalone_comments_are_distinguished():
    comments = find_comments("x = 1  # trailing\n# standalone\ny = 2\n")
    assert [c.inline for c in comments] == [True, False]


def test_find_comments_never_raises_on_broken_source():
    assert find_comments("def f(:\n  # comment\n") == []


def test_docstrings_found_by_scope():
    docs = find_docstrings(BASE_SRC)
    assert docs["Editor._index_columns"] == "Return the column list."


def test_owner_is_the_innermost_symbol():
    spans = [("m.A", 1, 20), ("m.A.f", 5, 10)]
    assert owner_of(7, spans) == "m.A.f"
    assert owner_of(3, spans) == "m.A"
    assert owner_of(99, spans) is None


def test_documents_are_possible_not_definite(two_trees, profile):
    """A comment can be stale or wrong. CLAIMED intent, not behaviour."""
    base_root, arm_root = two_trees
    spans, modules = _spans(arm_root, profile)
    docs = patch_documents(arm_root, base_root, ["mypkg/schema.py"],
                           {"mypkg.schema.Editor._index_columns"}, spans, modules)
    assert all(d.confidence == "possible" for d in docs)


def test_whole_repo_extraction_emits_no_documents(extract):
    """Volume control: 710 comment facts on requests alone bought two rows."""
    assert not list(extract(CAND_SRC).of_kind(FactKind.DOCUMENTS))


def test_two_hashes_still_flag_comment_only_changes(extract):
    """The hash signal and the text signal are independent, both kept."""
    commented = BASE_SRC.replace(
        '        return Columns(table, columns)\n',
        '        # explanatory note\n        return Columns(table, columns)\n')
    a = defines(extract(BASE_SRC))["mypkg.core.Editor._index_columns"]
    b = defines(extract(commented))["mypkg.core.Editor._index_columns"]
    assert a["semantic_body_hash"] == b["semantic_body_hash"]
    assert a["source_body_hash"] != b["source_body_hash"]


# --------------------------------------------------------------------------
# NOISE RULES -- from real Django and astropy runs
# --------------------------------------------------------------------------

from static_analysis.extractors.comments import leaf_symbols

DIVIDERS = (
    'class Editor:\n'
    '    """Emits schema statements."""\n'
    '\n'
    '    # Overrideable SQL templates\n'
    '    sql_create = "CREATE"\n'
    '\n'
    '    # Core utility functions\n'
    '\n'
    '    def _index_columns(self, table, columns):\n'
    '        return Columns(table, columns)\n'
)


def test_leaf_symbols_drops_containers():
    assert leaf_symbols({"m.Editor", "m.Editor._index_columns"}) == \
           {"m.Editor._index_columns"}
    assert leaf_symbols({"m.Editor"}) == {"m.Editor"}


def test_class_level_dividers_do_not_surface(tmp_path, profile):
    """django/db/backends/base/schema.py has six of these.

    They sit inside the class but outside any method, so they were attributed
    to the class -- which counts as changed whenever a method inside it
    changes. All six appeared on every Django instance in both arms.
    """
    changed = DIVIDERS.replace(
        '        return Columns(table, columns)\n',
        '        # If table is a Table instance, use its table name\n'
        '        return Columns(table.table, columns)\n')

    def build(name, source):
        root = tmp_path / name
        package = root / "mypkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "schema.py").write_text(source)
        return root

    base_root, arm_root = build("b", DIVIDERS), build("a", changed)
    result = LibCSTExtractor().run(arm_root, profile)
    docs = patch_documents(
        arm_root, base_root, ["mypkg/schema.py"],
        # both the class and the method count as changed -- as they really do
        {"mypkg.schema.Editor", "mypkg.schema.Editor._index_columns"},
        result.spans_by_file, result.module_by_file,
    )
    texts = [d.attrs["text"] for d in docs]
    assert texts == ["If table is a Table instance, use its table name"]
    assert "Core utility functions" not in texts


# --------------------------------------------------------------------------
# EXPRESSION-LEVEL CONSTRUCTS -- the pydata__xarray-6461 hole
# --------------------------------------------------------------------------

XARRAY_BASE = (
    'def where(cond, x, y, keep_attrs=None):\n'
    '    if keep_attrs is True:\n'
    '        keep_attrs = lambda attrs, context: attrs[1]\n'
    '    return apply_ufunc(cond, x, y)\n'
)
XARRAY_GOLD = XARRAY_BASE.replace(
    'lambda attrs, context: attrs[1]',
    'lambda attrs, context: getattr(x, "attrs", {})')
XARRAY_CAND = XARRAY_BASE.replace(
    'lambda attrs, context: attrs[1]',
    'lambda attrs, context: attrs[1] if len(attrs) > 1 else {}')


def test_lambda_is_a_definition(extract):
    """A lambda is an expression, not a FunctionDef -- but it is still a body."""
    names = set(defines(extract(XARRAY_BASE)))
    assert "mypkg.core.where.<lambda#1>" in names


def test_lambda_body_change_is_visible(extract):
    """Without this, both xarray-6461 arms looked identical."""
    before = defines(extract(XARRAY_BASE))["mypkg.core.where.<lambda#1>"]
    after = defines(extract(XARRAY_GOLD))["mypkg.core.where.<lambda#1>"]
    assert before["semantic_body_hash"] != after["semantic_body_hash"]


def test_ternary_is_a_branch(extract):
    """`A if cond else B` is an IfExp, not an If statement."""
    branches = {f.attrs["condition"]: f.attrs["keyword"]
                for f in extract(XARRAY_CAND).of_kind(FactKind.BRANCHES_ON)}
    assert branches.get("len(attrs)>1") == "ifexp"


def test_xarray_6461_arms_become_distinguishable(extract):
    """The whole point: gold and candidate must not present identically."""
    from static_analysis.diff import delta
    base = extract(XARRAY_BASE)
    gold_delta = delta(base, extract(XARRAY_GOLD))
    cand_delta = delta(base, extract(XARRAY_CAND))

    assert not gold_delta.added
    added = cand_delta.added
    assert len(added) == 1
    assert added[0].kind is FactKind.BRANCHES_ON
    assert added[0].attrs["condition"] == "len(attrs)>1"
    assert added[0].subject.qname == "mypkg.core.where.<lambda#1>"


def test_anonymous_names_are_positional_not_line_based(extract):
    """A line number must never enter an identity."""
    shifted = "\n\n\n\n" + XARRAY_BASE
    assert set(defines(extract(XARRAY_BASE))) == set(defines(extract(shifted)))


def test_multiple_lambdas_in_one_function_are_numbered(extract):
    facts = extract("def f():\n    a = lambda: 1\n    b = lambda: 2\n")
    names = set(defines(facts))
    assert "mypkg.core.f.<lambda#1>" in names
    assert "mypkg.core.f.<lambda#2>" in names


def test_branches_inside_a_lambda_belong_to_the_lambda(extract):
    branch = next(iter(extract(XARRAY_CAND).of_kind(FactKind.BRANCHES_ON)
                       ), None)
    owners = {f.subject.qname
              for f in extract(XARRAY_CAND).of_kind(FactKind.BRANCHES_ON)}
    assert "mypkg.core.where.<lambda#1>" in owners


def test_anonymous_children_do_not_make_a_container():
    """xarray-6461: adding lambda facts silently dropped the comment.

    The comment sits in `where`. Once `where.<lambda#1>` also counted as
    changed, `where` was reclassified as a container and its comment vanished.
    A lambda lives INSIDE its enclosing function, not beside it.
    """
    assert leaf_symbols({"m.where", "m.where.<lambda#1>"}) == \
           {"m.where", "m.where.<lambda#1>"}
    # a real method still makes its class a container
    assert leaf_symbols({"m.Editor", "m.Editor.method"}) == {"m.Editor.method"}


def test_comment_above_a_lambda_survives(tmp_path, profile):
    """The exact xarray-6461 candidate shape."""
    base = XARRAY_BASE
    candidate = XARRAY_BASE.replace(
        '        keep_attrs = lambda attrs, context: attrs[1]\n',
        '        # if x is a scalar, it has no attributes, so return an empty dict\n'
        '        keep_attrs = lambda attrs, context: attrs[1] if len(attrs) > 1 else {}\n')

    def build(name, source):
        root = tmp_path / name
        package = root / "mypkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "computation.py").write_text(source)
        return root

    base_root, arm_root = build("b", base), build("a", candidate)
    result = LibCSTExtractor().run(arm_root, profile)
    docs = patch_documents(
        arm_root, base_root, ["mypkg/computation.py"],
        {"mypkg.computation.where", "mypkg.computation.where.<lambda#1>"},
        result.spans_by_file, result.module_by_file,
    )
    assert [d.attrs["text"] for d in docs] == [
        "if x is a scalar, it has no attributes, so return an empty dict"
    ]
