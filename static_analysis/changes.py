"""Patch-owned structural changes derived from LibCST definition facts.

This module is deliberately independent of CodeQL facts.  It answers only
"what did the patch directly edit?" and is therefore safe to use for seed
construction: callers discovered later can never feed back into the seed set.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

from .schema import Fact, FactKind

UNPARSEABLE = "UNPARSEABLE"

ChangeKind = Literal[
    "added", "removed", "modified", "documentation_only", "formatting_only"
]


@dataclass(frozen=True, order=True)
class DefinitionKey:
    """Stable, non-location identity for one Python definition."""

    module: str
    qname: str
    container: str
    kind: str
    role: str
    occurrence: int

    @property
    def stable_id(self) -> str:
        return (
            f"{self.module}|{self.container}|{self.qname}|{self.kind}|"
            f"{self.role}|{self.occurrence}"
        )


@dataclass(frozen=True)
class DefinitionChange:
    key: DefinitionKey
    change: ChangeKind
    facets: tuple[str, ...]
    before: Fact | None = None
    after: Fact | None = None

    @property
    def qname(self) -> str:
        return self.key.qname


def definition_key(fact: Fact) -> DefinitionKey:
    """Build a stable key, with backwards-compatible fallbacks for old facts."""
    if fact.kind is not FactKind.DEFINES:
        raise ValueError("definition_key requires a defines fact")
    attrs = fact.attrs
    qname = fact.subject.qname
    module = attrs.get("module", "")
    if not module:
        span = fact.subject.span
        if span:
            from .extractors.naming import module_qname
            try:
                module = module_qname(span.file)
            except ValueError:
                module = qname.rsplit(".", 1)[0]
        else:
            module = qname.rsplit(".", 1)[0]
    container = attrs.get("lexical_container") or qname.rsplit(".", 1)[0]
    kind = attrs.get("definition_kind") or attrs.get("symbol_type", "definition")
    role = attrs.get("definition_role") or _legacy_role(fact)
    try:
        occurrence = int(attrs.get("definition_occurrence", "0"))
    except ValueError:
        occurrence = 0
    return DefinitionKey(module, qname, container, kind, role, occurrence)


def _legacy_role(fact: Fact) -> str:
    decorators = [item.strip() for item in fact.attrs.get("decorators", "").split(",")]
    for decorator in decorators:
        if decorator.endswith(".setter"):
            return "property_setter"
        if decorator.endswith(".deleter"):
            return "property_deleter"
        if decorator.endswith(".getter"):
            return "property_getter"
    terminal = {item.rsplit(".", 1)[-1] for item in decorators if item}
    if terminal & {"property", "cached_property"}:
        return "property_getter"
    if "classmethod" in terminal:
        return "classmethod"
    if "staticmethod" in terminal:
        return "staticmethod"
    return fact.attrs.get("symbol_type", "definition")


def definitions_by_key(facts: Iterable[Fact]) -> dict[DefinitionKey, Fact]:
    result: dict[DefinitionKey, Fact] = {}
    for fact in facts:
        if fact.kind is not FactKind.DEFINES:
            continue
        key = definition_key(fact)
        if key in result:
            # New extractor output always has an occurrence.  Refuse to hide a
            # collision in hand-built or legacy facts; assign the next stable
            # occurrence instead of silently overwriting it.
            occurrence = key.occurrence
            while key in result:
                occurrence += 1
                key = DefinitionKey(
                    key.module, key.qname, key.container, key.kind, key.role, occurrence
                )
        result[key] = fact
    return result


def compare_definitions(
    base_facts: Iterable[Fact], arm_facts: Iterable[Fact]
) -> list[DefinitionChange]:
    """Compare definitions without using positions or relational facts."""
    base = definitions_by_key(base_facts)
    arm = definitions_by_key(arm_facts)
    changes: list[DefinitionChange] = []

    base_groups = _by_core(base)
    arm_groups = _by_core(arm)
    for core in sorted(base_groups.keys() | arm_groups.keys()):
        before_items = list(base_groups.get(core, []))
        after_items = list(arm_groups.get(core, []))

        # First preserve definitions whose structure is identical even when a
        # newly inserted conditional definition shifts their occurrence.
        unmatched_before = set(range(len(before_items)))
        unmatched_after = set(range(len(after_items)))
        for before_index, (_, before) in enumerate(before_items):
            for after_index, (_, after) in enumerate(after_items):
                if after_index not in unmatched_after:
                    continue
                if _full_fingerprint(before) == _full_fingerprint(after):
                    unmatched_before.discard(before_index)
                    unmatched_after.discard(after_index)
                    break

        remaining_before = [before_items[index] for index in sorted(unmatched_before)]
        remaining_after = [after_items[index] for index in sorted(unmatched_after)]
        paired = min(len(remaining_before), len(remaining_after))
        for index in range(paired):
            key, before = remaining_before[index]
            _, after = remaining_after[index]
            facets = _changed_facets(before, after)
            if not facets:
                continue
            semantic = tuple(item for item in facets
                             if item not in {"documentation", "formatting"})
            if semantic:
                change: ChangeKind = "modified"
            elif "documentation" in facets:
                change = "documentation_only"
            else:
                change = "formatting_only"
            changes.append(DefinitionChange(key, change, tuple(facets), before, after))
        for key, before in remaining_before[paired:]:
            changes.append(DefinitionChange(
                key, "removed", ("definition",), before, None
            ))
        for key, after in remaining_after[paired:]:
            changes.append(DefinitionChange(
                key, "added", ("definition",), None, after
            ))
    return sorted(changes, key=lambda item: (item.key, item.change))


def _by_core(definitions: dict[DefinitionKey, Fact]):
    groups: dict[tuple[str, str, str, str, str], list[tuple[DefinitionKey, Fact]]] = {}
    for key, fact in definitions.items():
        core = (key.module, key.qname, key.container, key.kind, key.role)
        groups.setdefault(core, []).append((key, fact))
    for values in groups.values():
        values.sort(key=lambda item: item[0].occurrence)
    return groups


def _fingerprint(fact: Fact) -> tuple[str, ...]:
    attrs = fact.attrs
    kind = attrs.get("definition_kind") or attrs.get("symbol_type", "")
    if kind == "class":
        return (
            *_value(attrs, "header_hash", "bases", "keywords", "decorators"),
            *_value(attrs, "semantic_direct_body_hash", "semantic_body_hash"),
        )
    return (
        *_value(attrs, "signature_hash", "params", "defaults", "returns", "symbol_type"),
        *_value(attrs, "decorators_hash", "decorators"),
        attrs.get("semantic_body_hash", ""),
    )


def _full_fingerprint(fact: Fact) -> tuple[str, ...]:
    attrs = fact.attrs
    kind = attrs.get("definition_kind") or attrs.get("symbol_type", "")
    source = (
        _value(attrs, "source_direct_body_hash", "source_body_hash")
        if kind == "class" else (attrs.get("source_body_hash", ""),)
    )
    return (*_fingerprint(fact), attrs.get("documentation_hash", ""), *source)


def _changed_facets(before: Fact, after: Fact) -> list[str]:
    a, b = before.attrs, after.attrs
    kind = a.get("definition_kind") or a.get("symbol_type", "")
    changed: list[str] = []

    if kind == "class":
        if _value(a, "header_hash", "bases", "keywords", "decorators") != \
                _value(b, "header_hash", "bases", "keywords", "decorators"):
            changed.append("class_header")
        semantic_a = _value(a, "semantic_direct_body_hash", "semantic_body_hash")
        semantic_b = _value(b, "semantic_direct_body_hash", "semantic_body_hash")
        semantic_source_a = _value(a, "source_direct_body_hash", "source_body_hash")
        semantic_source_b = _value(b, "source_direct_body_hash", "source_body_hash")
        if semantic_a != semantic_b:
            changed.append("class_body")
        elif _unparseable(semantic_a, semantic_b) and semantic_source_a != semantic_source_b:
            changed.append("unparseable_body")
    else:
        if _value(a, "signature_hash", "params", "defaults", "returns", "symbol_type") != \
                _value(b, "signature_hash", "params", "defaults", "returns", "symbol_type"):
            changed.append("signature")
        if _value(a, "decorators_hash", "decorators") != \
                _value(b, "decorators_hash", "decorators"):
            changed.append("decorators")
        semantic_a = (a.get("semantic_body_hash", ""),)
        semantic_b = (b.get("semantic_body_hash", ""),)
        semantic_source_a = a.get("source_body_hash", "")
        semantic_source_b = b.get("source_body_hash", "")
        if semantic_a != semantic_b:
            changed.append("body")
        elif _unparseable(semantic_a, semantic_b) and semantic_source_a != semantic_source_b:
            # Two UNPARSEABLE sentinels compare equal even when the code
            # differs.  Without this branch a real edit would be filed as
            # formatting and never seeded.  Fail closed instead.
            changed.append("unparseable_body")

    documentation_changed = (
        a.get("documentation_hash", "") != b.get("documentation_hash", "")
        or a.get("comments_hash", "") != b.get("comments_hash", "")
    )
    if documentation_changed:
        changed.append("documentation")
    elif semantic_source_a != semantic_source_b and not changed:
        changed.append("formatting")
    return changed


def _unparseable(*values: tuple[str, ...]) -> bool:
    return any(UNPARSEABLE in value for value in values)


def _value(attrs: dict[str, str], primary: str, *fallback: str) -> tuple[str, ...]:
    if primary in attrs:
        return (attrs.get(primary, ""),)
    return tuple(attrs.get(key, "") for key in fallback)


def behavioral_changes(changes: Iterable[DefinitionChange]) -> list[DefinitionChange]:
    return [change for change in changes
            if change.change not in {"documentation_only", "formatting_only"}]


def changed_qnames(changes: Iterable[DefinitionChange]) -> set[str]:
    return {change.qname for change in behavioral_changes(changes)}


def seed_facts(
    changes: Iterable[DefinitionChange], side: Literal["base", "arm"]
) -> list[Fact]:
    """Exact definition records that should seed one side of a comparison."""
    selected: list[Fact] = []
    for change in behavioral_changes(changes):
        fact = change.before if side == "base" else change.after
        if fact is not None:
            selected.append(fact)
    return selected


def decorated_start(fact: Fact) -> int | None:
    """Start line including decorators (LibCST spans start at ``def``)."""
    span = fact.subject.span
    if span is None:
        return None
    if span.decorated_start_line is not None:
        return min(span.decorated_start_line, span.start_line)
    return span.start_line


def seed_span(fact: Fact, definitions: Iterable[Fact]) -> tuple[str, int, int] | None:
    """The exact span CodeQL receives for one seed definition.

    Functions are seeded from their first decorator to their last line, so a
    CodeQL anchor on either the decorator or the ``def`` line falls inside.
    A class is narrowed to its header and direct statements before the first
    nested definition: its full span contains every method, which would turn
    all sibling methods into seeds.  Class-level statements after the first
    method are still covered, because CodeQL anchors the class scope itself
    on its first line and seeds the whole scope.
    """
    span = fact.subject.span
    if span is None:
        return None
    start = decorated_start(fact) or span.start_line
    end = span.end_line
    kind = fact.attrs.get("definition_kind") or fact.attrs.get("symbol_type")
    if kind == "class":
        child_starts = [
            decorated_start(other) or other.subject.span.start_line
            for other in definitions
            if other.kind is FactKind.DEFINES
            and other.subject.span is not None
            and other.subject.span.file == span.file
            and other.subject.qname.startswith(fact.subject.qname + ".")
            and span.start_line < other.subject.span.start_line <= span.end_line
        ]
        if child_starts:
            end = max(span.start_line, min(child_starts) - 1)
    return (span.file, start, end)


def seed_spans(seed_definitions: Iterable[Fact],
               all_facts: Iterable[Fact]) -> list[tuple[str, int, int]]:
    definitions = [fact for fact in all_facts if fact.kind is FactKind.DEFINES]
    spans = {seed_span(fact, definitions) for fact in seed_definitions}
    return sorted(span for span in spans if span is not None)
