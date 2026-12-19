"""Containers: GapIndex and FactSet.

GAPINDEX -- why it exists
-------------------------
A gap report that nothing reads is decoration.  The rule that makes it
protective lives in the differ (Stage 5):

    before emitting "the candidate REMOVED fact X",
    ask whether we could even SEE X in the candidate arm.

If a gap covers it, the honest answer is INDETERMINATE, not REMOVED.  Without
that check, a Cython boundary reads as a deletion and you report drift that
does not exist.

FACTSET -- why canonical output matters
---------------------------------------
Stage 5's null test compares base against itself and demands an empty result.
That only works if the same tree always produces byte-identical output.  So
FactSet sorts, deduplicates, and serialises deterministically.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Iterator

from .schema import Fact, FactKind, Gap


class GapIndex:
    """Fast "are we blind here?" lookups.

    Two-level: exact match on (kind, scope) first, then walk up the dotted or
    slashed prefixes so a module-level gap covers the symbols inside it.
    """

    def __init__(self, gaps: Iterable[Gap] = ()):
        self._gaps: list[Gap] = list(gaps)
        self._by_scope: dict[str, list[Gap]] = defaultdict(list)
        for gap in self._gaps:
            self._by_scope[gap.scope].append(gap)

    def __len__(self) -> int:
        return len(self._gaps)

    def __iter__(self) -> Iterator[Gap]:
        return iter(self._gaps)

    def add(self, gap: Gap) -> None:
        self._gaps.append(gap)
        self._by_scope[gap.scope].append(gap)

    @staticmethod
    def _ancestors(qname: str) -> list[str]:
        """`a.b.c` -> [a.b.c, a.b, a];  `a/b/c.py` -> [a/b/c.py, a/b, a]."""
        separator = "/" if "/" in qname and "." not in qname.split("/")[0] else "."
        parts = qname.split(separator)
        return [separator.join(parts[:i]) for i in range(len(parts), 0, -1)]

    def covering(self, kind: FactKind, qname: str) -> list[Gap]:
        """Every gap that blinds us to `kind` facts about `qname`."""
        found: list[Gap] = []
        for scope in self._ancestors(qname):
            for gap in self._by_scope.get(scope, ()):
                if gap.covers(kind, qname):
                    found.append(gap)
        # a path-shaped qname may also be covered by a slash-scoped gap
        if "/" in qname:
            for scope in qname.split("/")[0:1]:
                for gap in self._by_scope.get(scope, ()):
                    if gap.covers(kind, qname) and gap not in found:
                        found.append(gap)
        return found

    def is_blind(self, kind: FactKind, qname: str) -> bool:
        return bool(self.covering(kind, qname))

    def worst_severity(self, kind: FactKind, qname: str) -> str | None:
        """`absent` wins over `degraded`; None if we can see fine."""
        severities = {g.severity for g in self.covering(kind, qname)}
        if "absent" in severities:
            return "absent"
        if "degraded" in severities:
            return "degraded"
        return None

    def mark_near_patch(self, changed_symbols: Iterable[str]) -> "GapIndex":
        """Flag gaps that sit on or under a symbol the patch touched.

        "143 unknown types somewhere in Django" is noise.  "unknown type at the
        exact expression the patch changed" is a finding.  This is what makes
        the difference.
        """
        changed = list(changed_symbols)
        updated: list[Gap] = []
        for gap in self._gaps:
            near = any(
                symbol == gap.scope
                or symbol.startswith(gap.scope + ".")
                or gap.scope.startswith(symbol + ".")
                or symbol.startswith(gap.scope + "/")
                or gap.scope.startswith(symbol + "/")
                for symbol in changed
            )
            updated.append(gap.model_copy(update={"near_patch": near}))
        return GapIndex(updated)

    def to_json(self) -> str:
        payload = [g.model_dump(mode="json") for g in self._gaps]
        payload.sort(key=lambda g: (g["scope"], g["tool"], g["severity"]))
        return json.dumps(payload, sort_keys=True, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "GapIndex":
        return cls(Gap(**item) for item in json.loads(text))


class FactSet:
    """An ordered, deduplicated, canonically-serialisable set of facts."""

    def __init__(self, facts: Iterable[Fact] = ()):
        seen: dict[tuple, Fact] = {}
        for fact in facts:
            key = fact.identity()
            if key in seen:
                seen[key] = _merge(seen[key], fact)
            else:
                seen[key] = fact
        self._facts = [seen[k] for k in sorted(seen)]

    def __len__(self) -> int:
        return len(self._facts)

    def __iter__(self) -> Iterator[Fact]:
        return iter(self._facts)

    def __eq__(self, other) -> bool:
        return isinstance(other, FactSet) and self.identities() == other.identities()

    def identities(self) -> set[tuple]:
        return {f.identity() for f in self._facts}

    def by_identity(self) -> dict[tuple, Fact]:
        return {f.identity(): f for f in self._facts}

    def of_kind(self, kind: FactKind) -> "FactSet":
        return FactSet(f for f in self._facts if f.kind == kind)

    def about(self, qname: str) -> "FactSet":
        return FactSet(
            f for f in self._facts
            if f.subject.qname == qname or (f.object and f.object.qname == qname)
        )

    def to_json(self) -> str:
        """Canonical.  Same facts in -> byte-identical text out, always."""
        return json.dumps(
            [f.model_dump(mode="json") for f in self._facts],
            sort_keys=True,
            indent=2,
            separators=(",", ": "),
        )

    @classmethod
    def from_json(cls, text: str) -> "FactSet":
        return cls(Fact(**item) for item in json.loads(text))

    def write(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")
        return path

    @classmethod
    def read(cls, path: Path) -> "FactSet":
        return cls.from_json(Path(path).read_text(encoding="utf-8"))


def _merge(existing: Fact, incoming: Fact) -> Fact:
    """Two analysers found the same fact.  Keep both as provenance.

    Two independent tools agreeing is stronger evidence than one, so the
    merged confidence is the higher of the two.
    """
    observations = tuple(dict.fromkeys(existing.observations + incoming.observations))
    confidence = "definite" if "definite" in (existing.confidence, incoming.confidence) else "possible"
    return existing.model_copy(update={"observations": observations, "confidence": confidence})
