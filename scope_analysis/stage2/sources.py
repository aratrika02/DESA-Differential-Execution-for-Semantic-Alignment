"""Parsed source files and the syntax node behind a definition span.

Stage 2 reads each edited definition twice -- as it was in the base tree and
as it is in the patched tree -- with Python's own parser (`ast`).  `ast` drops
comments and formatting, which is exactly what behavioural comparison wants,
and `ast.unparse` gives a canonical text for an expression, so two spellings of
the same expression compare equal.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

DEFINITION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


@dataclass
class ParsedFile:
    path: str
    text: str
    tree: ast.Module | None
    error: str | None = None

    @property
    def lines(self) -> list[str]:
        return self.text.splitlines()


@dataclass
class Sources:
    """Files of one tree (base or patched): text read once, parsed on demand."""
    root: Path
    _text: dict[str, str] = field(default_factory=dict)
    _lines: dict[str, list[str]] = field(default_factory=dict)
    _parsed: dict[str, ParsedFile] = field(default_factory=dict)

    def raw(self, rel: str) -> str:
        if rel not in self._text:
            path = Path(self.root) / rel
            self._text[rel] = path.read_text(encoding="utf-8", errors="replace") \
                if path.is_file() else ""
        return self._text[rel]

    def lines(self, rel: str) -> list[str]:
        if rel not in self._lines:
            self._lines[rel] = self.raw(rel).splitlines()
        return self._lines[rel]

    def file(self, rel: str) -> ParsedFile:
        if rel not in self._parsed:
            text = self.raw(rel)
            try:
                tree = ast.parse(text) if text else None
                error = None if text else "file missing"
            except SyntaxError as exc:
                tree, error = None, f"syntax error at line {exc.lineno}: {exc.msg}"
            self._parsed[rel] = ParsedFile(rel, text, tree, error)
        return self._parsed[rel]

    def node(self, span: dict | None, kind: str | None = None):
        """The definition node whose `def`/`class`/`lambda` starts and ends on
        the span's lines.  Returns (node, problem)."""
        if not span:
            return None, "no span"
        parsed = self.file(span["file"])
        if parsed.tree is None:
            return None, parsed.error or "unparsed"
        start, end = span["start_line"], span["end_line"]
        # Stage 0 site spans start at the first decorator; `ast` puts a
        # definition at its `def`/`class` line.  LibCST may also count trailing
        # comment lines into a body, which `ast` does not.
        hits = [n for n in ast.walk(parsed.tree)
                if isinstance(n, DEFINITION_NODES)
                and start in (n.lineno, _first_decorator_line(n))
                and (getattr(n, "end_lineno", None) or start) <= end]
        if kind == "lambda":
            hits = [n for n in hits if isinstance(n, ast.Lambda)]
        elif kind in ("function", "class"):
            hits = [n for n in hits if not isinstance(n, ast.Lambda)]
        if not hits:
            return None, f"no definition at {span['file']}:{start}-{end}"
        widest = max(n.end_lineno for n in hits)
        hits = sorted((n for n in hits if n.end_lineno == widest), key=lambda n: n.col_offset)
        if len(hits) > 1:
            return hits[0], f"{len(hits)} definitions share {span['file']}:{start}-{end}; used the first"
        return hits[0], None


def _first_decorator_line(node) -> int | None:
    decorators = getattr(node, "decorator_list", None)
    return min(d.lineno for d in decorators) if decorators else None


def text(node) -> str:
    """Canonical source text of an expression (formatting-independent)."""
    try:
        return ast.unparse(node)
    except Exception:          # pragma: no cover - ast.unparse covers valid trees
        return "<unprintable>"


def short(value: str, limit: int = 120) -> str:
    value = " ".join(value.split())
    return value if len(value) <= limit else value[: limit - 3] + "..."


def shape(node) -> str:
    """A coarse, stable description of an expression's form."""
    if node is None:
        return "none"
    if isinstance(node, ast.Constant):
        return "none" if node.value is None else "literal"
    if isinstance(node, ast.Name):
        return "name"
    if isinstance(node, ast.Attribute):
        return "attribute"
    if isinstance(node, ast.Call):
        return "call"
    if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict, ast.ListComp,
                         ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        return "collection"
    if isinstance(node, ast.Subscript):
        return "subscript"
    if isinstance(node, ast.IfExp):
        return "conditional"
    if isinstance(node, (ast.Compare, ast.BoolOp)) or (
            isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)):
        return "comparison"
    if isinstance(node, ast.Lambda):
        return "lambda"
    return "other"
