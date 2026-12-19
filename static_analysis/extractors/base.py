"""What every analyser looks like from the outside.

One interface, so the pipeline can add or drop an analyser without the
normaliser, differ, scoper or report knowing anything changed.

TWO RULES FOR EVERY EXTRACTOR
-----------------------------
1. `run` must not raise.  A file that fails to parse becomes a Gap and the
   run continues.  One bad file in Django must not lose you the other 4000.

2. `capabilities` is declared UP FRONT, before running.  Given a repo profile,
   an extractor says what it can and cannot see.  That is what lets the health
   report say "call evidence is partial here because the package is Cython"
   instead of silently reporting fewer facts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Literal, Protocol

from ..schema import Fact, FactKind, Gap

Capability = Literal["full", "partial", "none"]


@dataclass
class ExtractorResult:
    """Everything one analyser produced on one arm."""

    facts: list[Fact] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)

    # {relative path: [(qname, start_line, end_line), ...]} and
    # {relative path: module qname}. Not facts -- working data the
    # patch-scoped comment pass uses to attribute a comment to a symbol.
    spans_by_file: dict[str, list[tuple[str, int, int]]] = field(default_factory=dict)
    module_by_file: dict[str, str] = field(default_factory=dict)

    files_seen: int = 0
    files_failed: int = 0
    seconds: float = 0.0

    def extend(self, other: "ExtractorResult") -> None:
        self.facts.extend(other.facts)
        self.gaps.extend(other.gaps)
        self.spans_by_file.update(other.spans_by_file)
        self.module_by_file.update(other.module_by_file)
        self.files_seen += other.files_seen
        self.files_failed += other.files_failed
        self.seconds += other.seconds

    def summary(self) -> str:
        return (
            f"{len(self.facts)} facts, {len(self.gaps)} gaps, "
            f"{self.files_seen} files ({self.files_failed} failed), "
            f"{self.seconds:.1f}s"
        )


class Extractor(Protocol):
    name: str
    version: str

    def capabilities(self, profile) -> dict[FactKind, Capability]:
        """What can this tool see in THIS repository?"""

    def run(self, root, profile, only_files: Iterable[str] | None = None) -> ExtractorResult:
        """Analyse a source tree.  Must not raise."""
