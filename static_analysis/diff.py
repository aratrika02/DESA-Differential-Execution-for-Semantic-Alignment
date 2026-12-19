"""Stage 5b -- the differ.

Compares two fact sets and reports what changed.  Four buckets:

    ADDED          in the arm, not in base
    REMOVED        in base, not in the arm -- and we could SEE the arm
    INDETERMINATE  in base, not in the arm -- but we were BLIND there
    MODIFIED       same thing, different details

THE INDETERMINATE BUCKET IS THE POINT
-------------------------------------
Without it, "the analyser could not read this Cython file" and "the candidate
deleted this call" produce identical output.  You would report drift that does
not exist, and nothing would tell you.

So before calling anything REMOVED, the differ asks the GapIndex whether it
could even see there.  A gap covering the symbol turns REMOVED into
INDETERMINATE.

WHY MODIFIED NEEDS A CORRELATION KEY
------------------------------------
Fact identity includes attrs, so a function whose body changed has a different
identity -- strictly it is one fact removed and another added.  True, but
unreadable:

    REMOVED  defines Editor._index_columns  semantic_body_hash=aaa
    ADDED    defines Editor._index_columns  semantic_body_hash=bbb

The correlation key is identity MINUS attrs: (kind, subject, object, relation).
When exactly one fact on each side shares a correlation key, it is reported as
MODIFIED with an attribute-level diff. When several share one -- two `if`
statements in the same function, say -- there is no principled pairing, so we
fall back to plain add/remove. That is the honest answer, not a guess.

This is the generic differ. Per-kind diff policies stay deferred until the
Stage 6 ablation shows the generic rule losing something.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .factset import FactSet, GapIndex
from .schema import Fact, FactKind


def correlation_key(fact: Fact) -> tuple:
    """Identity minus attrs -- 'the same thing, possibly with new details'."""
    return (
        fact.kind.value,
        fact.subject.qname,
        fact.object.qname if fact.object else None,
        fact.relation,
    )


@dataclass
class Modified:
    before: Fact
    after: Fact

    def changed_attrs(self) -> dict[str, tuple[str, str]]:
        keys = set(self.before.attrs) | set(self.after.attrs)
        return {
            key: (self.before.attrs.get(key, ""), self.after.attrs.get(key, ""))
            for key in sorted(keys)
            if self.before.attrs.get(key) != self.after.attrs.get(key)
        }


@dataclass
class Indeterminate:
    fact: Fact
    reason: str
    severity: str          # "absent" or "degraded"


@dataclass
class Delta:
    """What one patch did, relative to base."""

    added: list[Fact] = field(default_factory=list)
    removed: list[Fact] = field(default_factory=list)
    modified: list[Modified] = field(default_factory=list)
    indeterminate: list[Indeterminate] = field(default_factory=list)

    def is_empty(self) -> bool:
        """True when nothing changed.  The null test asserts this."""
        return not (self.added or self.removed or self.modified or self.indeterminate)

    def __len__(self) -> int:
        return (len(self.added) + len(self.removed)
                + len(self.modified) + len(self.indeterminate))

    def summary(self) -> str:
        return (f"+{len(self.added)} -{len(self.removed)} "
                f"~{len(self.modified)} ?{len(self.indeterminate)}")

    def of_kind(self, kind: FactKind) -> "Delta":
        return Delta(
            added=[f for f in self.added if f.kind == kind],
            removed=[f for f in self.removed if f.kind == kind],
            modified=[m for m in self.modified if m.before.kind == kind],
            indeterminate=[i for i in self.indeterminate if i.fact.kind == kind],
        )

    def subjects(self) -> set[str]:
        """Every symbol this delta says something about."""
        names = {f.subject.qname for f in self.added}
        names |= {f.subject.qname for f in self.removed}
        names |= {m.before.subject.qname for m in self.modified}
        names |= {i.fact.subject.qname for i in self.indeterminate}
        return names

    # ---- serialisation ---------------------------------------------------

    def to_json(self) -> str:
        return json.dumps({
            "counts": {
                "added": len(self.added), "removed": len(self.removed),
                "modified": len(self.modified),
                "indeterminate": len(self.indeterminate),
            },
            "added": [f.model_dump(mode="json") for f in self.added],
            "removed": [f.model_dump(mode="json") for f in self.removed],
            "modified": [
                {
                    "fact_id": m.before.fact_id,
                    "kind": m.before.kind.value,
                    "subject": m.before.subject.qname,
                    "changed_attrs": {k: {"before": b, "after": a}
                                      for k, (b, a) in m.changed_attrs().items()},
                    "span_after": m.after.subject.span.model_dump(mode="json")
                                  if m.after.subject.span else None,
                }
                for m in self.modified
            ],
            "indeterminate": [
                {
                    "fact_id": i.fact.fact_id,
                    "kind": i.fact.kind.value,
                    "subject": i.fact.subject.qname,
                    "severity": i.severity,
                    "reason": i.reason,
                }
                for i in self.indeterminate
            ],
        }, indent=2, sort_keys=True)

    def write(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")
        return path


# --------------------------------------------------------------------------

def delta(
    base: FactSet | Iterable[Fact],
    arm: FactSet | Iterable[Fact],
    gaps: GapIndex | None = None,
) -> Delta:
    """Compare base against one patched arm.

    `gaps` are the ARM's gaps.  A fact missing from the arm because the arm's
    analyser went blind is INDETERMINATE, not REMOVED.
    """
    base = base if isinstance(base, FactSet) else FactSet(base)
    arm = arm if isinstance(arm, FactSet) else FactSet(arm)
    gaps = gaps or GapIndex()

    base_by_identity = base.by_identity()
    arm_by_identity = arm.by_identity()

    identical = base_by_identity.keys() & arm_by_identity.keys()
    only_base = {k: base_by_identity[k] for k in base_by_identity.keys() - identical}
    only_arm = {k: arm_by_identity[k] for k in arm_by_identity.keys() - identical}

    result = Delta()

    # Pair up "same thing, new details" before falling back to add/remove.
    base_groups = _group(only_base.values())
    arm_groups = _group(only_arm.values())

    paired_base: set[tuple] = set()
    paired_arm: set[tuple] = set()

    for key in base_groups.keys() & arm_groups.keys():
        before_list, after_list = base_groups[key], arm_groups[key]
        # Only pair when it is unambiguous. Two `if`s in one function share a
        # correlation key and there is no principled way to match them up.
        if len(before_list) == 1 and len(after_list) == 1:
            result.modified.append(Modified(before_list[0], after_list[0]))
            paired_base.add(before_list[0].identity())
            paired_arm.add(after_list[0].identity())

    for identity, fact in only_arm.items():
        if identity not in paired_arm:
            result.added.append(fact)

    for identity, fact in only_base.items():
        if identity in paired_base:
            continue
        severity = gaps.worst_severity(fact.kind, fact.subject.qname)
        if severity:
            covering = gaps.covering(fact.kind, fact.subject.qname)
            result.indeterminate.append(Indeterminate(
                fact=fact,
                reason=covering[0].reason if covering else "covered by a gap",
                severity=severity,
            ))
        else:
            result.removed.append(fact)

    result.added.sort(key=lambda f: f.identity())
    result.removed.sort(key=lambda f: f.identity())
    result.modified.sort(key=lambda m: m.before.identity())
    result.indeterminate.sort(key=lambda i: i.fact.identity())
    return result


def _group(facts: Iterable[Fact]) -> dict[tuple, list[Fact]]:
    groups: dict[tuple, list[Fact]] = defaultdict(list)
    for fact in facts:
        groups[correlation_key(fact)].append(fact)
    return groups
