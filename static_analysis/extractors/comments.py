"""Comments and docstrings, scoped to what the patch touched.

WHY SCOPED
----------
A whole-repo comment pass on `psf/requests` produced 710 comment facts and
nearly doubled the fact set -- to gain maybe two rows that mattered.  Cost was
never the issue (0.07s of a 3.7s run); volume was.  Every extra fact is diff
noise and storage for no signal.

So: only the symbols the patch changed.

WHY NOT PARSE THE DIFF TEXT
---------------------------
Reading `+` lines for a leading `#` misfires on

    +    error_template = "# not a comment"

That is a string, not a comment.  Instead we tokenize the PATCHED FILE and
keep comments whose line falls inside a changed symbol.  Two files instead of
eight hundred, and the tokenizer already knows what is a string.

THREE STATUSES
--------------
    added         the patch author wrote it -- the reasoning signal
    removed       the author deleted an explanation -- also meaningful
    pre_existing  already there, untouched. Weaker, but it is what the author
                  was looking at while editing

TWO NOISE RULES, LEARNED FROM REAL RUNS
---------------------------------------
1. LEAF ATTRIBUTION.  django/db/backends/base/schema.py has six section
   dividers between methods -- "Actions", "Core utility functions", and so on.
   They sit inside the CLASS but outside any method, so they were attributed
   to the class. The class counts as changed whenever a method inside it
   changes, so all six surfaced on every Django instance in both arms,
   twelve rows of nothing. A comment is now kept only when its innermost
   owner is the symbol that actually changed, not a container.

2. AUTHORED BY DEFAULT.  `pre_existing` comments are what the author was
   reading, not what they wrote. Useful occasionally, noisy always. They are
   collected but filtered out unless asked for.

On django__django-14434 these two rules take the document rows from 13 to 1 --
and the one that survives is the candidate's actual stated reasoning.

WHAT THESE ARE NOT
------------------
Behaviour.  A comment can be stale, wrong, aspirational, or absent.  It is
CLAIMED intent.  Confidence is `possible`: definite that the text exists, but
its content is an assertion by its author.
"""

from __future__ import annotations

import ast
import io
import tokenize
from dataclasses import dataclass
from pathlib import Path

from ..schema import Fact, FactKind, Observation, Span, Symbol

MAX_TEXT = 500          # anything longer is a licence header
MAX_PER_SYMBOL = 30

TOOL = "comments"


@dataclass
class Comment:
    text: str
    line: int
    inline: bool


def find_comments(source: str) -> list[Comment]:
    """Every comment in a file, with its line number.  Never raises."""
    found: list[Comment] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return found

    previous_end_row, previous_type = 0, None
    for token in tokens:
        if token.type == tokenize.COMMENT:
            inline = (
                previous_type not in (tokenize.NEWLINE, tokenize.NL,
                                      tokenize.INDENT, tokenize.DEDENT, None)
                and token.start[0] == previous_end_row
            )
            text = token.string.lstrip("#").strip()
            if text:
                found.append(Comment(text[:MAX_TEXT], token.start[0], inline))
        if token.type not in (tokenize.NL, tokenize.COMMENT):
            previous_type, previous_end_row = token.type, token.end[0]
    return found


def find_docstrings(source: str) -> dict[str, str]:
    """Docstring text keyed by dotted scope path within the module.

    e.g. {"Editor._index_columns": "Return the column list."}.  The empty key
    is the module docstring.  Callers prefix the module name for a qname.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}

    found: dict[str, str] = {}
    module_doc = ast.get_docstring(tree)
    if module_doc:
        found[""] = module_doc

    def walk(node, prefix: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                path = [*prefix, child.name]
                text = ast.get_docstring(child)
                if text:
                    found[".".join(path)] = text
                walk(child, path)

    walk(tree, [])
    return found


def owner_of(line: int, spans: list[tuple[str, int, int]]) -> str | None:
    """Innermost definition whose span contains this line."""
    best: tuple[str, int] | None = None
    for qname, start, end in spans:
        if start <= line <= end:
            width = end - start
            if best is None or width < best[1]:
                best = (qname, width)
    return best[0] if best else None


def _fact(qname: str, file: str, line: int, doc_type: str, status: str,
          text: str, observation: Observation) -> Fact:
    return Fact(
        kind=FactKind.DOCUMENTS,
        subject=Symbol(qname=qname,
                       span=Span(file=file, start_line=line, end_line=line)),
        relation="documents",
        attrs={"doc_type": doc_type, "status": status,
               "text": text.strip()[:MAX_TEXT]},
        confidence="possible",
        observations=(observation,),
    )


def leaf_symbols(changed: set[str]) -> set[str]:
    """Drop containers -- a class whose only change is a nested method.

    `Editor` and `Editor._index_columns` both count as changed when the method
    body moves. Only the method is a real site; the class is bookkeeping.

    ANONYMOUS CHILDREN DO NOT MAKE A CONTAINER.  A lambda lives inside its
    enclosing function's body, not beside it -- so `where` stays a real site
    even when `where.<lambda#1>` also changed.

    Found on pydata__xarray-6461: adding lambda facts silently dropped the
    candidate's comment, because the comment sits in `where` and `where` had
    just been reclassified as a container.
    """
    real_children = {q for q in changed if ".<" not in q}
    return {q for q in changed
            if not any(other != q and other.startswith(q + ".")
                       for other in real_children)}


def patch_documents(
    arm_root: Path | str,
    base_root: Path | str,
    changed_files: list[str],
    changed_symbols: set[str],
    spans_by_file: dict[str, list[tuple[str, int, int]]],
    module_by_file: dict[str, str],
    tool_version: str = "1",
    include_pre_existing: bool = False,
) -> list[Fact]:
    """Comments and docstrings written by this patch, in the symbols it changed.

    `spans_by_file`  {relative path: [(qname, start, end), ...]} from the ARM
    `module_by_file` {relative path: module qname}

    By default only comments the author ADDED, REMOVED or CHANGED are
    returned -- see the two noise rules above.
    """
    arm_root, base_root = Path(arm_root), Path(base_root)
    observation = Observation(tool=TOOL, tool_version=tool_version)
    facts: list[Fact] = []
    per_symbol: dict[str, int] = {}

    # Rule 1: only sites the patch really touched, never their containers.
    sites = leaf_symbols(changed_symbols)

    def keep(status: str) -> bool:
        # Rule 2: authored content by default.
        return include_pre_existing or status != "pre_existing"

    for relative in changed_files:
        if not relative.endswith(".py"):
            continue
        arm_file = arm_root / relative
        if not arm_file.is_file():
            continue

        arm_source = arm_file.read_text(encoding="utf-8", errors="replace")
        base_file = base_root / relative
        base_source = (base_file.read_text(encoding="utf-8", errors="replace")
                       if base_file.is_file() else "")

        spans = spans_by_file.get(relative, [])
        module = module_by_file.get(relative, "")

        # ---- comments ----------------------------------------------------
        base_texts = {c.text for c in find_comments(base_source)}
        arm_comments = find_comments(arm_source)
        arm_texts = {c.text for c in arm_comments}

        for comment in arm_comments:
            owner = owner_of(comment.line, spans) or module
            if owner not in sites:
                continue
            status = "added" if comment.text not in base_texts else "pre_existing"
            if not keep(status):
                continue
            if per_symbol.get(owner, 0) >= MAX_PER_SYMBOL:
                continue
            per_symbol[owner] = per_symbol.get(owner, 0) + 1
            facts.append(_fact(
                owner, relative, comment.line,
                "inline_comment" if comment.inline else "comment",
                status, comment.text, observation,
            ))

        # A deleted explanation is meaningful too.  Its old line no longer
        # exists in the arm, so it is attributed by owner, not by position.
        for comment in find_comments(base_source):
            if comment.text in arm_texts:
                continue
            owner = owner_of(comment.line, spans) or module
            if owner not in sites:
                continue
            facts.append(_fact(owner, relative, comment.line,
                               "comment", "removed", comment.text, observation))

        # ---- docstrings --------------------------------------------------
        base_docs = find_docstrings(base_source)
        arm_docs = find_docstrings(arm_source)

        for scope, text in arm_docs.items():
            qname = f"{module}.{scope}" if scope else module
            if qname not in sites:
                continue
            if base_docs.get(scope) == text:
                status = "pre_existing"
            elif scope not in base_docs:
                status = "added"
            else:
                status = "changed"
            if not keep(status):
                continue
            facts.append(_fact(qname, relative, _line_of(qname, spans),
                               "docstring", status, text, observation))

        for scope, text in base_docs.items():
            qname = f"{module}.{scope}" if scope else module
            if qname in sites and scope not in arm_docs:
                facts.append(_fact(qname, relative, _line_of(qname, spans),
                                   "docstring", "removed", text, observation))

    return facts


def _line_of(qname: str, spans: list[tuple[str, int, int]]) -> int:
    for name, start, _end in spans:
        if name == qname:
            return start
    return 1