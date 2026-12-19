"""Naming and hashing -- the two decisions Stage 4 rests on.

QUALIFIED NAMES
---------------
`django/db/backends/base/schema.py` + class BaseDatabaseSchemaEditor
                                    + method _create_unique_sql
    ->  django.db.backends.base.schema.BaseDatabaseSchemaEditor._create_unique_sql

Computed from the file path and the enclosing scopes, not from libcst's
FullyQualifiedNameProvider.  That provider exists to resolve IMPORTED names
("what does `Table` in this file actually refer to?"), which is a harder
problem and one we hand to CodeQL later.  For naming a definition by itself,
path-plus-scope is exact, fast, and does not vary with libcst version.

TWO BODY HASHES
---------------
    semantic_body_hash   comments, docstrings and formatting stripped
    source_body_hash     the source as written

    both changed        -> real code change
    only source changed -> comment or docstring only
    neither changed     -> untouched

Why two.  Gold patches often carry a comment explaining the fix -- a direct
hint about intent that the candidate will not have.  With one hash you cannot
tell that from a logic change.  With two you can detect it and quarantine it,
which is what the firewall needs.

The semantic hash uses Python's own `ast` module with `include_attributes=False`,
so it ignores comments, formatting AND line numbers by construction.  Docstrings
are removed explicitly because `ast` keeps them as ordinary string statements.
"""

from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path


def strip_prefixes(package_roots: list[str]) -> list[str]:
    """Container directories to drop from module names.

    A package root of `src/requests` means the importable name is
    `requests.x`, not `src.requests.x` -- `src/` is a container, not part of
    the package. Returns the parent of each root, longest first.
    """
    parents = {str(Path(root).parent) for root in package_roots}
    return sorted((p for p in parents if p not in (".", "")), key=len, reverse=True)


def module_qname(relative_path: str, prefixes: list[str] | None = None) -> str:
    """`django/db/models/query.py` -> `django.db.models.query`.

    A package's `__init__.py` names the package itself, so
    `django/db/__init__.py` -> `django.db`.

    `prefixes` are container directories to drop, so `src/requests/api.py`
    becomes `requests.api` -- the name you would actually import.
    """
    for prefix in prefixes or []:
        if relative_path.startswith(prefix + "/"):
            relative_path = relative_path[len(prefix) + 1:]
            break
    path = Path(relative_path)
    parts = list(path.parts)
    if not parts:
        raise ValueError("empty path")
    stem = path.stem
    if stem == "__init__":
        parts = parts[:-1]
    else:
        parts[-1] = stem
    if not parts:
        raise ValueError(f"cannot derive a module name from {relative_path!r}")
    return ".".join(parts)


def scoped_qname(module: str, scope_stack: list[str], name: str) -> str:
    """Join a module, its enclosing class/function names, and a definition."""
    return ".".join([module, *scope_stack, name])


# --------------------------------------------------------------------------
# hashing
# --------------------------------------------------------------------------

class _DocstringStripper(ast.NodeTransformer):
    """Remove docstrings.  `ast` keeps them as plain string expressions."""

    def _strip(self, node):
        body = getattr(node, "body", None)
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            node.body = body[1:] or [ast.Pass()]
        return node

    def visit_Module(self, node):
        self.generic_visit(node)
        return self._strip(node)

    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        return self._strip(node)

    def visit_AsyncFunctionDef(self, node):
        self.generic_visit(node)
        return self._strip(node)

    def visit_ClassDef(self, node):
        self.generic_visit(node)
        return self._strip(node)


def semantic_hash(source: str) -> str | None:
    """Fingerprint what the code DOES.  None if it will not parse.

    Blind to comments, docstrings, blank lines, indentation width and line
    numbers -- because `ast.dump(include_attributes=False)` records structure
    only.
    """
    try:
        tree = ast.parse(_dedent(source))
    except SyntaxError:
        # A function body may contain a multiline string whose contents begin
        # at column zero.  Text-based dedenting cannot distinguish those lines
        # from executable code, even though the original suite is valid.  Parse
        # the fragment inside a synthetic function as a fallback, preserving
        # every relative indentation level, then hash only the synthetic
        # function's body so the wrapper itself cannot affect identity.
        wrapped = "def __sdsl_body__():\n" + "\n".join(
            "    " + line for line in source.splitlines()
        )
        try:
            wrapper = ast.parse(wrapped)
        except SyntaxError:
            return None
        function = wrapper.body[0]
        tree = ast.Module(body=function.body, type_ignores=[])
    tree = _DocstringStripper().visit(tree)
    ast.fix_missing_locations(tree)
    dumped = ast.dump(tree, annotate_fields=True, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()[:16]


def source_hash(source: str) -> str:
    """Fingerprint the source as written -- comments included.

    Trailing whitespace and line endings are normalised so a stray CRLF or a
    trailing space is not reported as a change.  Everything else counts.
    """
    normalised = "\n".join(line.rstrip() for line in _dedent(source).splitlines())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


def _dedent(source: str) -> str:
    """Remove the common leading indentation, so a method body parses alone."""
    lines = source.splitlines()
    # LibCST can render a comment attached to a suite header at column zero,
    # followed by the actual suite body at its normal indentation.  Counting
    # that comment when finding the common indent leaves the body indented and
    # makes otherwise valid code fail in ``ast.parse``.  Comments carry no AST
    # semantics, so derive the indentation from executable lines and preserve
    # shallower comment-only lines as written.
    indents = [
        len(line) - len(line.lstrip())
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not indents:
        indents = [len(line) - len(line.lstrip()) for line in lines if line.strip()]
    if not indents:
        return source
    cut = min(indents)
    dedented = []
    for line in lines:
        if not line.strip():
            dedented.append("")
            continue
        indent = len(line) - len(line.lstrip())
        dedented.append(line[cut:] if indent >= cut else line)
    return "\n".join(dedented)


# --------------------------------------------------------------------------
# condition normalisation
# --------------------------------------------------------------------------

_WHITESPACE = re.compile(r"\s+")


def normalise_condition(source: str) -> str:
    """`if x>0 :` and `if x > 0:` must produce the same text.

    Otherwise a formatting change reads as a logic change.
    """
    text = _WHITESPACE.sub(" ", source.strip())
    for operator in ("==", "!=", "<=", ">=", "//", "**", "<", ">", "+", "-", "*", "/", "%"):
        text = text.replace(f" {operator} ", operator)
    text = text.replace("( ", "(").replace(" )", ")")
    text = text.replace("[ ", "[").replace(" ]", "]")
    text = text.replace(" ,", ",")
    for operator in ("==", "!=", "<=", ">="):
        text = text.replace(operator, f" {operator} ")
    return _WHITESPACE.sub(" ", text).strip()


def condition_operators(source: str) -> str:
    """Which comparison operators appear.  `x >= 0 and y < 3` -> `<,>=`.

    A narrowed guard (`>` becoming `>=`) is a classic drift shape, and this
    makes it visible without diffing the whole condition text.
    """
    try:
        tree = ast.parse(_dedent(source), mode="eval")
    except SyntaxError:
        try:
            tree = ast.parse(_dedent(source))
        except SyntaxError:
            return ""
    symbols = {
        ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=",
        ast.Gt: ">", ast.GtE: ">=", ast.Is: "is", ast.IsNot: "is not",
        ast.In: "in", ast.NotIn: "not in",
    }
    found = {
        symbols[type(op)]
        for node in ast.walk(tree)
        if isinstance(node, ast.Compare)
        for op in node.ops
        if type(op) in symbols
    }
    return ",".join(sorted(found))
