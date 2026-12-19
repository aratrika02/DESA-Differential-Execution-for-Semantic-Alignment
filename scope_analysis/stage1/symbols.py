"""Searchable index of base-commit definitions, built from LibCST facts.

Identities are Stage 0's stable ids, so a Stage 1 location can later be
compared directly with a Stage 0 edit site.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from typing import Iterable

from static_analysis.changes import decorated_start, definition_key
from static_analysis.schema import Fact, FactKind


@dataclass(frozen=True)
class Symbol:
    stable_id: str
    qname: str
    module: str
    container: str
    kind: str
    role: str
    file: str
    start: int
    end: int
    first_line: int            # including decorators
    bases: tuple[str, ...]
    params: tuple[str, ...]

    @property
    def name(self) -> str:
        return self.qname.rsplit(".", 1)[-1]

    @property
    def parts(self) -> list[str]:
        return self.qname.split(".")

    @property
    def is_lambda(self) -> bool:
        return self.kind == "lambda" or self.name.startswith("<")

    @property
    def public(self) -> bool:
        local = self.qname[len(self.module):].strip(".").split(".") if self.module else self.parts
        return not any(p.startswith("_") and not (p.startswith("__") and p.endswith("__"))
                       for p in local)

    @property
    def container_name(self) -> str:
        return self.container.rsplit(".", 1)[-1]


def name_tokens(name: str) -> set[str]:
    """`_create_unique_sql` -> {create, unique, sql}; `QuerySet` -> {query, set}."""
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower().split("_")
    return {w for w in words if len(w) >= 3}


def fold(name: str) -> str:
    """`queryset`, `query_set` and `QuerySet` all fold to `queryset`."""
    return name.replace("_", "").lower()


class SymbolIndex:
    def __init__(self, symbols: Iterable[Symbol]):
        self.symbols = sorted(symbols, key=lambda s: (s.file, s.start, s.end, s.stable_id))
        self.by_name: dict[str, list[Symbol]] = {}
        self.by_qname: dict[str, list[Symbol]] = {}
        self.by_file: dict[str, list[Symbol]] = {}
        self.by_id: dict[str, Symbol] = {}
        for symbol in self.symbols:
            self.by_id[symbol.stable_id] = symbol
            self.by_qname.setdefault(symbol.qname, []).append(symbol)
            self.by_file.setdefault(symbol.file, []).append(symbol)
            if not symbol.is_lambda:
                self.by_name.setdefault(symbol.name, []).append(symbol)
        self._starts = {f: [s.first_line for s in items] for f, items in self.by_file.items()}
        self.children: dict[str, set[str]] = {}
        for symbol in self.symbols:
            if symbol.kind == "class":
                for base in symbol.bases:
                    short = re.sub(r"\[.*$", "", base).rsplit(".", 1)[-1]
                    self.children.setdefault(short, set()).add(symbol.name)
        self.files = sorted(self.by_file)
        # Modules and the packages above them: `django.db` names a package,
        # not something defined in it.
        self.modules: set[str] = set()
        for symbol in self.symbols:
            parts = symbol.module.split(".") if symbol.module else []
            for k in range(1, len(parts) + 1):
                self.modules.add(".".join(parts[:k]))
        self.classes_by_folded: dict[str, list[Symbol]] = {}
        for symbol in self.symbols:
            if symbol.kind == "class":
                self.classes_by_folded.setdefault(fold(symbol.name), []).append(symbol)

    @classmethod
    def from_facts(cls, facts: Iterable[Fact]) -> "SymbolIndex":
        symbols = []
        for fact in facts:
            if fact.kind is not FactKind.DEFINES or fact.subject.span is None:
                continue
            key = definition_key(fact)
            span = fact.subject.span
            symbols.append(Symbol(
                stable_id=key.stable_id, qname=key.qname, module=key.module,
                container=key.container, kind=key.kind, role=key.role,
                file=span.file, start=span.start_line, end=span.end_line,
                first_line=decorated_start(fact) or span.start_line,
                bases=tuple(b for b in fact.attrs.get("bases", "").split(",") if b),
                params=tuple(p.lstrip("*") for p in fact.attrs.get("params", "").split(",") if p),
            ))
        return cls(symbols)

    # ---- lookups ---------------------------------------------------------

    def innermost(self, file: str, line: int, named_only: bool = False) -> Symbol | None:
        best = None
        for symbol in self.by_file.get(file, ()):
            if symbol.first_line <= line <= symbol.end:
                if named_only and symbol.is_lambda:
                    continue
                if best is None or (symbol.end - symbol.first_line) <= (best.end - best.first_line):
                    best = symbol
        return best

    def tail_matches(self, parts: list[str]) -> list[Symbol]:
        """Definitions whose qualified name ends with `parts`."""
        if not parts:
            return []
        out = []
        for symbol in self.by_name.get(parts[-1], ()):
            if symbol.parts[-len(parts):] == parts:
                out.append(symbol)
        return out

    def named(self, name: str, *, kind: str | None = None) -> list[Symbol]:
        items = self.by_name.get(name, [])
        return [s for s in items if kind is None or s.kind == kind]

    def accessors(self, symbol: Symbol) -> list[Symbol]:
        """Other property accessors sharing this qualified name."""
        return [s for s in self.by_qname.get(symbol.qname, ())
                if s.stable_id != symbol.stable_id and s.role.startswith("property_")]

    def classes_named(self, short: str) -> list[Symbol]:
        return [s for s in self.by_name.get(short, ()) if s.kind == "class"]

    def file_for_suffix(self, path: str) -> str | None:
        """Map a path written in an issue (possibly absolute, from another
        machine) to a base file by its longest matching suffix."""
        path = path.replace("\\", "/")
        best = None
        for file in self.files:
            if path == file or path.endswith("/" + file):
                if best is None or len(file) > len(best):
                    best = file
        if best is None:
            tail = path.rsplit("/", 1)[-1]
            hits = [f for f in self.files if f.endswith("/" + tail) or f == tail]
            if len(hits) == 1:
                best = hits[0]
        return best
