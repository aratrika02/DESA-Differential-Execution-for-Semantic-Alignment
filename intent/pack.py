"""Build lossless evidence packs from the static evidence layer's output.

A pack is what goes to the LLM.  It is assembled from files that already
exist under outputs/static/<instance>/<arm>/ plus the arm's source tree.

    delta.json         confirms that `diff` has been run
    documents.json     comments and docstrings the patch wrote
    patch_facts.json   files the patch added or removed
    libcst_facts.json  spans, so source can be sliced by symbol
    meta.json          analyser version, coverage
    work/<id>/<arm>/   the source itself

WHAT GOES IN, AND WHY
---------------------
Facts alone are not enough.  Two runs against xarray-6461 established that:
structural facts describe SHAPE, and behaviour lives in the OPERANDS.
`getattr(x, "attrs", {})` and `attrs[1]` differ entirely in their arguments,
and no fact kind carries those without becoming the code.

So a pack carries the BASE and AFTER source of each changed symbol, the complete
LibCST+CodeQL delta, and the base CodeQL neighbourhood touching that symbol.
The delta earns its place by choosing those symbols out of a repository the
model never sees.  On django-14434 that is 1 symbol from 858 files.

WHAT STAYS OUT
--------------
    instance_id     "django__django-14434" is public; the model may have
                    memorised the issue and the gold patch
    arm label       the reader must not be able to tell gold from candidate
    the issue text  that is a separate intent source; mixing it in means you
                    cannot tell which source did the work

SYMMETRY
--------
Every key is always present, empty when there is nothing.  If one arm omits
`stated_reasoning` and the other includes it, the arms differ in SHAPE and the
comparison measures presentation instead of semantics.
"""

from __future__ import annotations

import json
import random
from difflib import unified_diff
from dataclasses import dataclass
from pathlib import Path

from intent.linked import build_linked_code
from static_analysis.diff import Delta, delta as compute_delta
from static_analysis.factset import FactSet, GapIndex
from static_analysis.schema import Fact, FactKind

ARMS = ("base", "gold", "candidate")


class PackError(Exception):
    pass


@dataclass
class Sources:
    """Where everything for one instance lives on disk."""

    instance_id: str
    static_dir: Path      # outputs/static/<instance_id>
    work_dir: Path        # work/<instance_id>
    manifest: dict

    @classmethod
    def load(cls, instance_id: str, outputs="outputs", work="work") -> "Sources":
        static_dir = Path(outputs) / "static" / instance_id
        work_dir = Path(work) / instance_id
        manifest_path = work_dir / "input_manifest.json"

        if not static_dir.is_dir():
            raise PackError(
                f"no static output for {instance_id}\n"
                f"run: python -m static_analysis.cli extract {instance_id}"
            )
        if not manifest_path.exists():
            raise PackError(
                f"no manifest for {instance_id}\n"
                f"run: python -m input.cli prepare {instance_id}"
            )
        return cls(instance_id, static_dir, work_dir,
                   json.loads(manifest_path.read_text(encoding="utf-8")))

    def read(self, arm: str, name: str, default=None):
        path = self.static_dir / arm / name
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def arm_root(self, arm: str) -> Path:
        return Path(self.manifest["arms"][arm]["path"])


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def leaf_symbols(names: set[str]) -> set[str]:
    """Drop containers.

    A class counts as changed whenever a method inside it changes. Only the
    method is a real site. Anonymous children (`f.<lambda#1>`) live INSIDE
    their parent, so they do not make the parent a container.
    """
    real = {q for q in names if ".<" not in q}
    return {q for q in names
            if not any(other != q and other.startswith(q + ".") for other in real)}


def changed_subjects(delta: dict) -> set[str]:
    names = {f["subject"]["qname"] for f in delta.get("added", [])}
    names |= {f["subject"]["qname"] for f in delta.get("removed", [])}
    names |= {m["subject"] for m in delta.get("modified", [])}
    return names


def spans_from_facts(facts: list[dict]) -> dict[str, list[dict]]:
    """{qname: [definition, ...]} without collapsing duplicate definitions.

    A property getter and its ``@name.setter`` deliberately share one qname.
    Keeping one span per qname silently discarded one accessor from the LLM
    packet even though the static layer correctly analysed both.
    """
    spans: dict[str, list[dict]] = {}
    for fact in facts:
        if fact.get("kind") != "defines":
            continue
        span = fact.get("subject", {}).get("span")
        if span:
            spans.setdefault(fact["subject"]["qname"], []).append({
                "span": span,
                "attrs": fact.get("attrs", {}),
                "fact_id": fact.get("fact_id", "") or Fact(**fact).fact_id,
            })
    for definitions in spans.values():
        definitions.sort(key=lambda item: (
            item["span"]["file"], item["span"]["start_line"],
            item["span"]["end_line"], item["attrs"].get("decorators", ""),
        ))
    return spans


def slice_source(arm_root: Path, span: dict) -> str:
    """The source lines a span covers, verbatim."""
    path = arm_root / span["file"]
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[span["start_line"] - 1: span["end_line"]])


def scope_block(
    delta: Delta,
    top_symbols: list[str],
    file_changes: list[dict],
    modules: set[str],
) -> dict:
    """Structural facts about the CHANGE, not about any one symbol.

    This is what the layer contributes that a diff cannot: how much of the
    repository moved, and how much did not.
    """
    constructor_writes = sorted({
        fact.object.qname if fact.object else fact.attrs.get("name", "")
        for fact in delta.added
        if fact.kind is FactKind.WRITES and fact.subject.qname.endswith(".__init__")
    } - {""})
    return {
        "symbols_changed": len(top_symbols),
        "modules": len(modules),
        "files_changed": len(file_changes),
        "files_added": sum(1 for f in file_changes if f["change"] == "added"),
        "files_removed": sum(1 for f in file_changes
                             if f["change"] in {"removed", "deleted"}),
        "files_modified": sum(1 for f in file_changes if f["change"] == "modified"),
        "branches_added": sum(1 for f in delta.added
                              if f.kind is FactKind.BRANCHES_ON),
        "branches_removed": sum(1 for f in delta.removed
                                if f.kind is FactKind.BRANCHES_ON),
        "functions_added": sum(1 for f in delta.added
                               if f.kind is FactKind.DEFINES),
        "is_cross_module": len(modules) > 1,
        "constructor_state_writes_added": constructor_writes,
    }


BLIND_SPOTS = [
    "only code one step from the edit is shown (linked_code, capped); deeper "
    "callers and overriding definitions were not examined, so a change confined "
    "to the definitions shown does not necessarily reach code that dispatches "
    "elsewhere",
    "runtime-resolved behaviour (descriptors, metaclasses, lazy objects, dynamic "
    "dispatch) is invisible to this analyser",
    "whether two different implementations compute the same result is not determined",
    "statement order within a function body is not represented in the scope facts",
]


def _factset(sources: Sources, arm: str, name: str) -> FactSet:
    path = sources.static_dir / arm / name
    return FactSet.read(path) if path.exists() else FactSet()


def _all_facts(sources: Sources, arm: str) -> FactSet:
    """The same merged fact universe used by ``static_analysis.cli diff``."""
    facts = list(_factset(sources, arm, "libcst_facts.json"))
    facts.extend(_factset(sources, arm, "codeql_facts.json"))
    if arm != "base":
        facts.extend(_factset(sources, arm, "patch_facts.json"))
    return FactSet(facts)


def _base_facts_for_arm(sources: Sources, arm: str) -> FactSet:
    """The common base queried with this arm's independent seed manifest."""
    facts = list(_factset(sources, "base", "libcst_facts.json"))
    pair_path = sources.static_dir / arm / "base_codeql_facts.json"
    if pair_path.exists():
        facts.extend(FactSet.read(pair_path))
    else:
        # Read old output layouts without forcing users to regenerate them.
        facts.extend(_factset(sources, "base", "codeql_facts.json"))
    return FactSet(facts)


def _all_gaps(sources: Sources, arm: str) -> GapIndex:
    gaps = []
    for name in ("libcst_gaps.json", "codeql_gaps.json"):
        path = sources.static_dir / arm / name
        if path.exists():
            gaps.extend(GapIndex.from_json(path.read_text(encoding="utf-8")))
    return GapIndex(gaps)


def _arm_delta(sources: Sources, arm: str) -> Delta:
    return compute_delta(_base_facts_for_arm(sources, arm), _all_facts(sources, arm),
                         _all_gaps(sources, arm))


def _fact_record(fact: Fact) -> dict:
    record = {
        "evidence_id": fact.fact_id,
        "kind": fact.kind.value,
        "subject": fact.subject.qname,
        "object": fact.object.qname if fact.object else None,
        "relation": fact.relation,
        "attributes": dict(fact.attrs),
        "confidence": fact.confidence,
        "observed_by": [item.model_dump(mode="json") for item in fact.observations],
    }
    if fact.subject.span:
        record["location"] = fact.subject.span.model_dump(mode="json")
    if fact.path:
        record["path"] = list(fact.path)
    return record


def _delta_record(result: Delta) -> dict:
    """A complete serialisation, including both sides of modified relations."""
    return {
        "counts": {
            "added": len(result.added),
            "removed": len(result.removed),
            "modified": len(result.modified),
            "indeterminate": len(result.indeterminate),
        },
        "added": [_fact_record(fact) for fact in result.added],
        "removed": [_fact_record(fact) for fact in result.removed],
        "modified": [{
            "before": _fact_record(change.before),
            "after": _fact_record(change.after),
            "changed_attributes": {
                key: {"before": before, "after": after}
                for key, (before, after) in change.changed_attrs().items()
            },
        } for change in result.modified],
        "indeterminate": [{
            "fact": _fact_record(item.fact),
            "severity": item.severity,
            "reason": item.reason,
        } for item in result.indeterminate],
    }


def _definition_sources(
    definitions: list[dict], arm_root: Path, phase: str
) -> list[dict]:
    records = []
    for index, definition in enumerate(definitions, 1):
        span = definition["span"]
        code = slice_source(arm_root, span)
        if not code:
            continue
        attrs = definition["attrs"]
        records.append({
            "evidence_id": definition["fact_id"] or f"{phase}-definition-{index}",
            "file": span["file"],
            "symbol_type": attrs.get("symbol_type", ""),
            "decorators": [item for item in attrs.get("decorators", "").split(",")
                           if item],
            "bases": [item for item in attrs.get("bases", "").split(",") if item],
            "source": code,
        })
    return records


def decorator_source(arm_root: Path, span: dict, recorded: str = "") -> list[str]:
    """The decorator lines directly above a definition, verbatim.

    LibCST spans start at ``def``/``class``, so decorators sit just outside
    them. Multi-line decorators are not walked; when the lines above do not
    start with ``@`` the recorded decorator names are used instead.
    """
    path = arm_root / span["file"]
    lines = []
    if path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace").splitlines()
        index = span["start_line"] - 2
        while index >= 0 and text[index].lstrip().startswith("@"):
            lines.insert(0, text[index])
            index -= 1
    if not lines and recorded:
        lines = [f"@{item}" for item in recorded.split(",") if item]
    return lines


def _decorator_sources(definitions: list[dict], arm_root: Path) -> list[list[str]]:
    """Decorator lines per definition, aligned with ``_definition_sources``."""
    return [
        decorator_source(arm_root, definition["span"],
                         definition["attrs"].get("decorators", ""))
        for definition in definitions
        if slice_source(arm_root, definition["span"])
    ]


def _source_diff(
    before: list[dict],
    after: list[dict],
    before_decorators: list[list[str]] | None = None,
    after_decorators: list[list[str]] | None = None,
) -> str:
    """Unified diff of a symbol's definitions.

    Decorator lines are included only when the decorators themselves
    changed (e.g. ``@lru_cache`` moved to another function). Otherwise the
    diff is exactly the definition bodies, as before.
    """
    def flat(items: list[dict]) -> list[str]:
        return [name for item in items for name in item.get("decorators", [])]

    show = flat(before) != flat(after)

    def text(items: list[dict], decorators: list[list[str]] | None) -> str:
        parts = []
        for index, item in enumerate(items):
            lines = []
            if show and decorators and index < len(decorators):
                if not item["source"].lstrip().startswith("@"):
                    lines = list(decorators[index])
            parts.append("\n".join(lines + [item["source"]]))
        return "\n\n".join(parts)

    before_text = text(before, before_decorators)
    after_text = text(after, after_decorators)
    return "\n".join(unified_diff(
        before_text.splitlines(), after_text.splitlines(),
        fromfile="BASE", tofile="AFTER", lineterm="",
    ))


def _file_change(fact: Fact, sources: Sources, arm: str, change: str) -> dict:
    path = fact.subject.qname
    root = sources.arm_root(arm if change == "added" else "base")
    source_path = root / path
    content = ""
    truncated = False
    if source_path.is_file():
        content = source_path.read_text(encoding="utf-8", errors="replace")
        if len(content) > 100_000:
            content = content[:100_000]
            truncated = True
    return {
        "evidence_id": fact.fact_id,
        "change": change,
        "path": path,
        "at_repo_root": fact.attrs.get("at_repo_root") == "true",
        "suffix": fact.attrs.get("suffix", ""),
        "content": content,
        "content_truncated": truncated,
    }


FILE_LEVEL_CONTEXT = 2


def _lines_around(root: Path, span: dict | None) -> dict | None:
    if not span:
        return None
    path = root / span["file"]
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(1, span["start_line"] - FILE_LEVEL_CONTEXT)
    end = min(len(lines), span["end_line"] + FILE_LEVEL_CONTEXT)
    return {"changed_lines": [span["start_line"], span["end_line"]],
            "shown_lines": [start, end],
            "text": "\n".join(lines[start - 1: end])}


def file_level_changes(stage0: dict, sources: Sources, arm: str) -> list[dict]:
    """Edits outside every definition (imports, module constants) in production files.

    Definition edits are in source_changes and new non-production files are in
    file_changes; this covers the rest, e.g. an import a changed function now
    relies on.  Whitespace-only edits are left out.
    """
    if not stage0:
        return []
    roles = {item["path"]: item.get("role") for item in stage0.get("file_changes", [])}
    records = []
    for site in stage0.get("edit_sites", []):
        if site.get("kind") != "file_scope" or site.get("edit_nature") == "whitespace":
            continue
        span = site.get("after_span") or site.get("before_span") or {}
        if roles.get(span.get("file")) != "production_source":
            continue
        records.append({
            "file": span["file"],
            "change": site.get("change"),
            "edit_nature": site.get("edit_nature"),
            "statement_kinds": site.get("statement_kinds", []),
            "before": (_lines_around(sources.arm_root("base"), site.get("before_span"))
                       if site.get("before_lines") else None),
            "after": (_lines_around(sources.arm_root(arm), site.get("after_span"))
                      if site.get("after_lines") else None),
        })
    records.sort(key=lambda r: (r["file"], (r["after"] or r["before"] or {})
                                .get("changed_lines", [0])[0]))
    return records


def _coverage(sources: Sources, arm: str) -> dict:
    libcst_meta = sources.read(arm, "meta.json", {})
    codeql_meta = sources.read(arm, "codeql_meta.json", {})
    libcst_gaps = sources.read(arm, "libcst_gaps.json", [])
    codeql_gaps = sources.read(arm, "codeql_gaps.json", [])
    return {
        "libcst": {
            "analyzer": f"{libcst_meta.get('tool', 'libcst')} "
                        f"{libcst_meta.get('tool_version', '')}".strip(),
            "files_analyzed_whole_repo": libcst_meta.get("files_seen", 0),
            "files_failed": libcst_meta.get("files_failed", 0),
            "capabilities": libcst_meta.get("capabilities", {}),
            "gaps": libcst_gaps,
        },
        "codeql": {
            "analyzer": f"{codeql_meta.get('tool', 'codeql')} "
                        f"{codeql_meta.get('tool_version', '')}".strip(),
            "queries": codeql_meta.get("queries", []),
            "capabilities": codeql_meta.get("capabilities", {}),
            "gaps": codeql_gaps,
        },
        "known_blind_spots": BLIND_SPOTS,
        "absence_warning": "A missing static fact is not proof that runtime behaviour "
                           "is absent, especially for properties, classes and dynamic "
                           "dispatch.",
    }


# --------------------------------------------------------------------------
# the builder
# --------------------------------------------------------------------------

def build_pack(sources: Sources, arm: str) -> dict:
    """One pack, for one arm.  Contains no arm label and no instance id."""
    stored_delta = sources.read(arm, "delta.json")
    if stored_delta is None:
        # delta.json is written by `diff`, not by `extract` -- easy to miss.
        raise PackError(
            f"{sources.instance_id}: no delta.json for arm {arm!r}\n"
            f"run: python -m static_analysis.cli diff {sources.instance_id}"
        )

    result = _arm_delta(sources, arm)
    base_libcst = sources.read("base", "libcst_facts.json", [])
    arm_libcst = sources.read(arm, "libcst_facts.json", [])
    base_spans = spans_from_facts(base_libcst)
    arm_spans = spans_from_facts(arm_libcst)

    stage0 = sources.read(arm, "stage0_scope.json", {})
    if stage0:
        leaves = sorted({item["qname"] for item in stage0["edited_symbols"]})
        documentation_only = stage0.get("documentation_only_symbols", [])
        formatting_only = stage0.get("formatting_only_symbols", [])
        affected_symbols = stage0.get("affected_symbols", [])
        downstream_dependencies = stage0.get("downstream_dependencies", [])
        changed_artifacts = stage0.get("changed_artifacts", [])
        modules = {item["module"] for item in stage0["edited_symbols"]
                   if item.get("module")}
    else:
        # Backwards-compatible fallback for packs built from old output.
        subjects = {
            fact.subject.qname
            for fact in [*result.added, *result.removed]
            if fact.kind not in {FactKind.ADDS_FILE, FactKind.REMOVES_FILE}
        }
        subjects |= {
            item.before.subject.qname for item in result.modified
            if item.before.kind not in {FactKind.ADDS_FILE, FactKind.REMOVES_FILE}
        }
        leaves = sorted(leaf_symbols(subjects))
        documentation_only = []
        formatting_only = []
        affected_symbols = []
        downstream_dependencies = []
        changed_artifacts = []
        modules = {
            span["span"]["file"] for qname in leaves
            for span in (arm_spans.get(qname) or base_spans.get(qname) or [])
        }
    # Anonymous symbols are shown through their parent's source, not separately.
    definition_names = set(base_spans) | set(arm_spans)
    top = [q for q in leaves if ".<" not in q and q in definition_names]

    base_root = sources.arm_root("base")
    arm_root = sources.arm_root(arm)
    source_changes = []
    for qname in top:
        before = _definition_sources(base_spans.get(qname, []), base_root, "base")
        after = _definition_sources(arm_spans.get(qname, []), arm_root, "after")
        source_changes.append({
            "subject": qname,
            "before_definitions": before,
            "after_definitions": after,
            "unified_diff": _source_diff(
                before, after,
                _decorator_sources(base_spans.get(qname, []), base_root),
                _decorator_sources(arm_spans.get(qname, []), arm_root),
            ),
        })

    linked_code = build_linked_code(stage0, source_changes, arm_spans, arm_root)

    file_changes = [
        _file_change(
            fact, sources, arm,
            "added" if fact.kind is FactKind.ADDS_FILE else "removed",
        )
        for fact in result.added
        if fact.kind in {FactKind.ADDS_FILE, FactKind.REMOVES_FILE}
    ]

    documents = _factset(sources, arm, "documents.json")
    stated = [{
        "evidence_id": fact.fact_id,
        "status": fact.attrs.get("status", ""),
        "doc_type": fact.attrs.get("doc_type", ""),
        "subject": fact.subject.qname,
        "text": fact.attrs.get("text", ""),
        "evidence_role": "author_claim_to_verify_against_source",
    } for fact in documents]

    changed_set = set(leaves)
    pair_base_relations = sources.static_dir / arm / "base_codeql_facts.json"
    base_relation_facts = (
        FactSet.read(pair_base_relations) if pair_base_relations.exists()
        else _factset(sources, "base", "codeql_facts.json")
    )
    base_relations = [
        _fact_record(fact)
        for fact in base_relation_facts
        if fact.subject.qname in changed_set
        or (fact.object is not None and fact.object.qname in changed_set)
    ]

    return {
        "pack_version": "5",
        "repo": sources.manifest["repo"],
        "changed_symbols": leaves,
        "documentation_only_symbols": documentation_only,
        "formatting_only_symbols": formatting_only,
        "affected_symbols": affected_symbols,
        "downstream_dependencies": downstream_dependencies,
        "changed_artifacts": changed_artifacts,
        "scope": scope_block(
            result, top,
            stage0.get("file_changes", file_changes) if stage0 else file_changes,
            modules,
        ),
        "source_changes": source_changes,
        "file_level_changes": file_level_changes(stage0, sources, arm),
        "linked_code": linked_code,
        "fact_delta": _delta_record(result),
        "base_relation_context": base_relations,
        "stated_reasoning": stated,
        "file_changes": file_changes,
        "coverage": {
            **_coverage(sources, arm),
            # Where Stage 0 knows its own lists are incomplete. Without this an
            # empty affected_symbols list on a property edit reads as "nothing
            # uses this", when it means "attribute users were not traced".
            "analysis_gaps": (stage0.get("coverage", {}).get("gaps", [])
                              if stage0 else []),
        },
    }


def build_comparison_context(sources: Sources, key: dict) -> dict:
    """Base facts that directly connect A's and B's changed symbols.

    This is stored for the later comparison call. It is deliberately not sent
    to either independent intent-extraction call.
    """
    changed = {}
    for arm in ("gold", "candidate"):
        stage0 = sources.read(arm, "stage0_scope.json", {})
        if stage0:
            changed[arm] = {item["qname"] for item in stage0["edited_symbols"]}
        else:
            changed[arm] = leaf_symbols(_arm_delta(sources, arm).subjects())
    label_for = {key["A"]: "A", key["B"]: "B"}
    relations = []
    for fact in _factset(sources, "base", "codeql_facts.json"):
        if fact.object is None or fact.subject.qname == fact.object.qname:
            continue
        for source_arm, target_arm in (("gold", "candidate"),
                                       ("candidate", "gold")):
            if (fact.subject.qname in changed[source_arm]
                    and fact.object.qname in changed[target_arm]):
                record = _fact_record(fact)
                record["subject_patch"] = label_for[source_arm]
                record["object_patch"] = label_for[target_arm]
                relations.append(record)
                break
    relations.sort(key=lambda row: (
        row["kind"], row["subject"], row.get("object") or "", row["evidence_id"]
    ))
    return {
        "context_version": "1",
        "shared_changed_symbols": sorted(changed["gold"] & changed["candidate"]),
        "relations_between_distinct_changed_symbols_in_base": relations,
        "meaning": "These are relationships in the common base version between "
                   "a symbol changed by A and a symbol changed by B. They are not "
                   "calls from one patched version into the other.",
    }


def build_pair(sources: Sources, shuffle: bool = True, seed: int | None = None) -> tuple[dict, dict]:
    """Both packs plus a key saying which is which.

    Order is randomised so you can read the comparison output without knowing
    which arm is gold. The key is written to a separate file -- do not open it
    until after you have recorded a verdict.
    """
    packs = {arm: build_pack(sources, arm) for arm in ("gold", "candidate")}
    order = ["gold", "candidate"]
    if shuffle:
        random.Random(seed if seed is not None else sources.instance_id).shuffle(order)

    labelled = {"A": packs[order[0]], "B": packs[order[1]]}
    key = {"instance_id": sources.instance_id,
           "A": order[0], "B": order[1],
           "note": "do not read this until a verdict has been recorded"}
    return labelled, key


def write_pair(instance_id: str, outputs="outputs", work="work") -> Path:
    sources = Sources.load(instance_id, outputs, work)
    labelled, key = build_pair(sources)
    out = Path(outputs) / "packs" / instance_id
    out.mkdir(parents=True, exist_ok=True)
    for label, pack in labelled.items():
        (out / f"pack_{label.lower()}.json").write_text(
            json.dumps(pack, indent=2, sort_keys=True), encoding="utf-8")
    (out / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    (out / "comparison_context.json").write_text(
        json.dumps(build_comparison_context(sources, key), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return out
