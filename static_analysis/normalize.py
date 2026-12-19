"""Stage 5a -- the normaliser.

One job: make the output depend on the CODE and nothing else.

Not on where the tree sits on disk, not on a temp directory name, not on when
it ran, not on the order the filesystem handed back files.

WHY THIS DECIDES WHETHER THE LAYER WORKS
----------------------------------------
The whole method is "the difference between gold's facts and candidate's facts
tells us something".  That only holds if a difference means the CODE differed.
If a run sometimes embeds `/tmp/xyz123/` in a span, or returns facts in a
different order, then some of your differences are noise and you cannot tell
which ones.  Every result becomes unusable and nothing warns you.

The extractors already emit repo-relative paths, so most of this is a safety
net.  It is here because the next extractor might not be so careful, and
because a safety net you can test is worth more than an assumption.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from .schema import Fact, FactKind, Gap, Span, Symbol

# Things that must never appear in a fact.
_ABSOLUTE = re.compile(r"^(/|[A-Za-z]:[\\/])")
_TEMP_DIR = re.compile(r"(/tmp/[^/]+|/var/folders/[^/]+/[^/]+/[^/]+)")
_WHITESPACE = re.compile(r"\s+")

# Worktree directory names, so `work/<instance>/gold/x.py` -> `x.py`.
_ARM_SEGMENT = re.compile(r"(^|/)(base|gold|candidate)(/)")


def relativise(path: str, root: Path | str | None = None) -> str:
    """Make a path repo-relative and POSIX-style.

    Handles three cases: already relative (pass through), under the given root
    (strip it), or absolute from somewhere else (strip up to the arm segment).
    """
    text = str(path).replace("\\", "/")
    if root is not None:
        root_text = str(Path(root)).replace("\\", "/").rstrip("/")
        if text.startswith(root_text + "/"):
            return text[len(root_text) + 1:]
    if _ABSOLUTE.match(text):
        text = _TEMP_DIR.sub("", text)
        match = _ARM_SEGMENT.search(text)
        if match:
            return text[match.end():]
        return text.lstrip("/")
    return text


def collapse(text: str) -> str:
    """Squash runs of whitespace, so reformatting is not a change."""
    return _WHITESPACE.sub(" ", text.strip())


def normalise_fact(fact: Fact, root: Path | str | None = None) -> Fact:
    """Strip everything machine-specific from one fact."""
    subject = _normalise_symbol(fact.subject, root)
    obj = _normalise_symbol(fact.object, root) if fact.object else None
    attrs = {key: collapse(value) for key, value in fact.attrs.items()}
    path = tuple(relativise(step, root) if "/" in step else step
                 for step in fact.path) if fact.path else None
    return fact.model_copy(update={
        "subject": subject, "object": obj, "attrs": attrs, "path": path,
    })


def _normalise_symbol(symbol: Symbol, root) -> Symbol:
    span = symbol.span
    if span is not None:
        span = Span(file=relativise(span.file, root),
                    start_line=span.start_line, end_line=span.end_line,
                    decorated_start_line=span.decorated_start_line)
    qname = symbol.qname
    if "/" in qname:                      # file-path subjects (adds_file)
        qname = relativise(qname, root)
    return Symbol(qname=qname, span=span)


def normalise_gap(gap: Gap, root: Path | str | None = None) -> Gap:
    return gap.model_copy(update={
        "scope": relativise(gap.scope, root) if "/" in gap.scope else gap.scope,
        "reason": collapse(gap.reason),
    })


def normalise(facts: Iterable[Fact], root: Path | str | None = None) -> list[Fact]:
    """Normalise a whole set.  Sorting and deduplication happen in FactSet."""
    return [normalise_fact(f, root) for f in facts]


def audit(facts: Iterable[Fact]) -> list[str]:
    """Find anything machine-specific that survived.  Empty list means clean.

    Run this in CI. It catches a leak the moment a new extractor introduces
    one, rather than three weeks later when the null test starts flickering.
    """
    problems: list[str] = []
    for fact in facts:
        for label, value in _locations(fact):
            if _ABSOLUTE.match(value):
                problems.append(f"{fact.fact_id}: absolute path in {label}: {value}")
            if _TEMP_DIR.search(value):
                problems.append(f"{fact.fact_id}: temp directory in {label}: {value}")
    return problems


def _locations(fact: Fact) -> list[tuple[str, str]]:
    """Fields that are SUPPOSED to hold paths, and could therefore leak one.

    DOCUMENTS attrs are excluded on purpose: they carry arbitrary human text.
    The banner comment at the top of requests/__init__.py begins

        /__) _ _ _ _ _/ _

    which is ASCII art, not a filesystem path. Scanning free text for
    path-shaped strings produces false alarms and teaches you to ignore the
    audit -- which is worse than not having it.
    """
    found = [("subject.qname", fact.subject.qname)]
    if fact.subject.span:
        found.append(("subject.span.file", fact.subject.span.file))
    if fact.object:
        found.append(("object.qname", fact.object.qname))
        if fact.object.span:
            found.append(("object.span.file", fact.object.span.file))
    if fact.kind is not FactKind.DOCUMENTS:
        found += [(f"attrs.{k}", v) for k, v in fact.attrs.items()]
    found += [(f"path[{i}]", p) for i, p in enumerate(fact.path or ())]
    return found
