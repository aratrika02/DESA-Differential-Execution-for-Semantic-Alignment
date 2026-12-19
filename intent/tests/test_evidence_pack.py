from __future__ import annotations

import json
from pathlib import Path

from intent.llm import cache_key
from intent.pack import Sources, build_comparison_context, build_pack
from intent.prompt import INTENT_PROMPT_VERSION, build_intent_prompt
from static_analysis.factset import FactSet, GapIndex
from static_analysis.schema import Fact, FactKind, Observation, Span, Symbol


OBS = (Observation(tool="test", tool_version="1"),)


def definition(qname, start, end, body_hash, decorators=""):
    return Fact(
        kind=FactKind.DEFINES,
        subject=Symbol(qname=qname, span=Span(
            file="pkg/model.py", start_line=start, end_line=end,
        )),
        relation="defines",
        attrs={
            "symbol_type": "function" if ".value" in qname or qname.endswith("use")
                           else "class",
            "decorators": decorators,
            "semantic_body_hash": body_hash,
            "source_body_hash": body_hash,
        },
        confidence="definite",
        observations=OBS,
    )


def relation(kind, subject, obj, **attrs):
    return Fact(
        kind=kind,
        subject=Symbol(qname=subject, span=Span(
            file="pkg/model.py", start_line=10, end_line=10,
        )),
        object=Symbol(qname=obj),
        relation=kind.value,
        attrs=attrs,
        confidence="possible",
        observations=OBS,
    )


def fixture_sources(tmp_path):
    static = tmp_path / "outputs" / "static" / "case"
    work = tmp_path / "work" / "case"
    roots = {arm: work / arm for arm in ("base", "gold", "candidate")}
    base_source = """class C:
    @property
    def value(self):
        return self._value
    @value.setter
    def value(self, new):
        self._value = new

def use():
    return C().value
"""
    candidate_source = base_source.replace("self._value = new", "self._value = int(new)")
    gold_source = base_source.replace("return C().value", "return str(C().value)")
    for arm, source in (("base", base_source), ("gold", gold_source),
                        ("candidate", candidate_source)):
        path = roots[arm] / "pkg" / "model.py"
        path.parent.mkdir(parents=True)
        path.write_text(source, encoding="utf-8")
        (static / arm).mkdir(parents=True)

    base_defs = [
        definition("pkg.model.C", 1, 7, "class-base"),
        definition("pkg.model.C.value", 2, 4, "getter", "property"),
        definition("pkg.model.C.value", 5, 7, "setter-base", "value.setter"),
        definition("pkg.model.use", 9, 10, "use-base"),
    ]
    candidate_defs = [
        definition("pkg.model.C", 1, 7, "class-candidate"),
        definition("pkg.model.C.value", 2, 4, "getter", "property"),
        definition("pkg.model.C.value", 5, 7, "setter-candidate", "value.setter"),
        definition("pkg.model.use", 9, 10, "use-base"),
    ]
    gold_defs = [
        *base_defs[:3],
        definition("pkg.model.use", 9, 10, "use-gold"),
    ]

    base_codeql = [
        relation(FactKind.CALLS, "pkg.model.use", "pkg.model.C.value",
                 calltype="CallTypeNormalMethod"),
        relation(FactKind.READS, "pkg.model.C.value", "self._value",
                 readform="attribute"),
    ]
    candidate_codeql = [
        base_codeql[0],
        relation(FactKind.READS, "pkg.model.C.value", "self._value",
                 readform="global"),
        relation(FactKind.WRITES, "pkg.model.C.value", "self._value",
                 writeform="attribute"),
    ]

    for arm, facts, codeql in (
        ("base", base_defs, base_codeql),
        ("gold", gold_defs, base_codeql),
        ("candidate", candidate_defs, candidate_codeql),
    ):
        FactSet(facts).write(static / arm / "libcst_facts.json")
        FactSet(codeql).write(static / arm / "codeql_facts.json")
        GapIndex().to_json()
        (static / arm / "libcst_gaps.json").write_text("[]", encoding="utf-8")
        (static / arm / "codeql_gaps.json").write_text("[]", encoding="utf-8")
        (static / arm / "meta.json").write_text(json.dumps({
            "tool": "libcst", "tool_version": "test", "files_seen": 1,
            "files_failed": 0, "capabilities": {"defines": "full"},
        }), encoding="utf-8")
        (static / arm / "codeql_meta.json").write_text(json.dumps({
            "tool": "codeql", "tool_version": "test", "queries": ["calls"],
            "capabilities": {"calls": "partial"},
        }), encoding="utf-8")
        if arm != "base":
            (static / arm / "delta.json").write_text("{}", encoding="utf-8")

    manifest = {
        "repo": "example/repo",
        "arms": {arm: {"path": str(root)} for arm, root in roots.items()},
    }
    return Sources("case", static, work, manifest)


def test_pack_contains_both_property_definitions_and_complete_evidence(tmp_path):
    sources = fixture_sources(tmp_path)

    pack = build_pack(sources, "candidate")

    assert pack["pack_version"] == "5"
    assert pack["changed_symbols"] == ["pkg.model.C.value"]
    change = pack["source_changes"][0]
    assert len(change["before_definitions"]) == 2
    assert len(change["after_definitions"]) == 2
    assert [item["decorators"] for item in change["after_definitions"]] == [
        ["property"], ["value.setter"],
    ]
    assert "self._value = int(new)" in change["unified_diff"]

    added = pack["fact_delta"]["added"]
    assert any(item["kind"] == "writes" for item in added)
    modified = pack["fact_delta"]["modified"]
    changed_read = next(item for item in modified
                        if item["before"]["kind"] == "reads")
    assert changed_read["before"]["object"] == "self._value"
    assert changed_read["after"]["object"] == "self._value"
    assert any(item["kind"] == "calls" for item in pack["base_relation_context"])


def test_comparison_context_is_anonymous_and_uses_base_relations(tmp_path):
    sources = fixture_sources(tmp_path)

    context = build_comparison_context(
        sources, {"A": "gold", "B": "candidate"},
    )

    assert context["shared_changed_symbols"] == []
    [edge] = context["relations_between_distinct_changed_symbols_in_base"]
    assert edge["subject"] == "pkg.model.use"
    assert edge["object"] == "pkg.model.C.value"
    assert edge["subject_patch"] == "A"
    assert edge["object_patch"] == "B"
    assert "gold" not in json.dumps(context)
    assert "candidate" not in json.dumps(context)


def test_independent_prompt_has_one_field_and_no_other_patch(tmp_path):
    pack = build_pack(fixture_sources(tmp_path), "candidate")

    prompt = build_intent_prompt(pack)

    assert '"intent"' in prompt
    assert "exactly one JSON object with one field" in prompt
    assert "another implementation" in prompt
    assert "PACK A" not in prompt
    assert "PACK B" not in prompt


def test_cache_separates_prompt_versions_systems_and_repeat_runs():
    common = ("prompt", "vendor/model", "high")
    first = cache_key(*common, prompt_version=INTENT_PROMPT_VERSION,
                      system="intent", cache_variant="run1")
    assert first != cache_key(*common, prompt_version="other",
                              system="intent", cache_variant="run1")
    assert first != cache_key(*common, prompt_version=INTENT_PROMPT_VERSION,
                              system="other", cache_variant="run1")
    assert first != cache_key(*common, prompt_version=INTENT_PROMPT_VERSION,
                              system="intent", cache_variant="run2")


def test_intent_prompt_explains_context_sections_are_not_changes():
    prompt = build_intent_prompt({})
    assert INTENT_PROMPT_VERSION.startswith("intent-extract-v")
    for section in ("affected_symbols", "downstream_dependencies", "changed_artifacts",
                    "documentation_only_symbols", "formatting_only_symbols"):
        assert section in prompt
    assert "Do not describe affected_symbols or downstream_dependencies as changes" in prompt
    assert "attribute_users_not_traced" in prompt


def test_pack_carries_stage0_gaps_and_keeps_key_without_stage0(tmp_path):
    sources = fixture_sources(tmp_path)
    assert build_pack(sources, "candidate")["coverage"]["analysis_gaps"] == []
    gap = {"kind": "attribute_users_not_traced", "edit": "property_getter",
           "reason": "0 means not traced", "stable_id": "x"}
    (sources.static_dir / "candidate" / "stage0_scope.json").write_text(json.dumps({
        "edited_symbols": [{"qname": "pkg.model.C.value", "module": "pkg.model"}],
        "coverage": {"gaps": [gap]},
    }), encoding="utf-8")
    assert build_pack(sources, "candidate")["coverage"]["analysis_gaps"] == [gap]


def test_file_level_changes_shows_import_edit(tmp_path):
    sources = fixture_sources(tmp_path)
    for arm, text in (("base", "import a\n"), ("candidate", "import a, b\n")):
        root = Path(sources.manifest["arms"][arm]["path"])
        (root / "pkg").mkdir(parents=True, exist_ok=True)
        (root / "pkg" / "mod.py").write_text(text + "x = 1\n", encoding="utf-8")
    span = {"file": "pkg/mod.py", "start_line": 1, "end_line": 1}
    stage0 = {
        "edited_symbols": [{"qname": "pkg.model.C.value", "module": "pkg.model"}],
        "file_changes": [{"path": "pkg/mod.py", "role": "production_source", "change": "modified"},
                         {"path": "repro.py", "role": "reproduction_scenario", "change": "added"}],
        "edit_sites": [
            {"kind": "file_scope", "change": "modified", "edit_nature": "code",
             "statement_kinds": ["import"], "before_span": span, "after_span": span,
             "before_lines": [1], "after_lines": [1]},
            {"kind": "file_scope", "change": "modified", "edit_nature": "whitespace",
             "before_span": span, "after_span": span, "before_lines": [], "after_lines": []},
            {"kind": "file_scope", "change": "added", "edit_nature": "unanalysed_python",
             "after_span": {"file": "repro.py", "start_line": 1, "end_line": 1},
             "after_lines": [1]},
        ],
    }
    (sources.static_dir / "candidate" / "stage0_scope.json").write_text(
        json.dumps(stage0), encoding="utf-8")
    changes = build_pack(sources, "candidate")["file_level_changes"]
    assert len(changes) == 1
    assert changes[0]["before"]["text"].startswith("import a\n")
    assert changes[0]["after"]["text"].startswith("import a, b")
    assert changes[0]["statement_kinds"] == ["import"]
