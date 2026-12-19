"""Stage 4 -- the LibCST extractor.

Reads Python structure without running it.  Emits four fact kinds:

    defines      every function and class, with two body hashes
    branches_on  every if / while condition
    raises       every raise site
    catches      every except clause

WHY LIBCST AND NOT `ast`
------------------------
LibCST keeps the source exactly as written -- comments, spacing, positions --
so we can compute a source-level hash and report accurate spans.  The stdlib
`ast` module discards all of that.  We use `ast` too, but only for the
SEMANTIC hash, where discarding formatting is exactly what we want.

EXPRESSION-LEVEL CONSTRUCTS
---------------------------
`defines` originally covered `def` and `class` only, and `branches_on` only
`if`/`while` STATEMENTS.  That left a hole, found on pydata__xarray-6461:

    gold:       keep_attrs = lambda attrs, context: getattr(x, "attrs", {})
    candidate:  keep_attrs = lambda attrs, context: attrs[1] if len(attrs) > 1 else {}

A lambda is an expression, not a FunctionDef.  A ternary is an IfExp, not an
If.  So both patches presented identically -- one modified `defines` on
`where` -- and the real difference was invisible.

Lambdas now emit `defines` with their own body hashes, and ternaries emit
`branches_on`.  Both are named by position within the enclosing symbol
(`where.<lambda#1>`), because an expression has no name of its own and a line
number must never enter an identity.

WHAT THIS ANSWERS
-----------------
    Q1  which functions did the patch change?          -> defines + body hashes
    Q2  did gold and candidate touch the SAME place?   -> compare the two lists
    Q4  did a new `if` condition appear?               -> branches_on

Q2 is the first real drift signal in the pipeline and it needs only this
extractor.  On django__django-14434 both patches land in schema.py, so
file-level comparison cannot separate them -- function-level can.
"""

from __future__ import annotations

import hashlib
import io
import time
import tokenize
from pathlib import Path
from typing import Iterable

import libcst as cst
from libcst.metadata import MetadataWrapper, PositionProvider

from ..schema import Fact, FactKind, Gap, Observation, Span, Symbol
from .base import Capability, ExtractorResult
from .naming import (
    condition_operators,
    module_qname,
    normalise_condition,
    scoped_qname,
    semantic_hash,
    source_hash,
    strip_prefixes,
)

NAME = "libcst"


def _extractor_source_hash() -> str:
    """Short hash of the source files that decide what facts look like."""
    digest = hashlib.sha256()
    here = Path(__file__).resolve().parent
    for name in ("cst.py", "naming.py"):
        digest.update((here / name).read_bytes())
    return digest.hexdigest()[:10]


def _span_lines(span: Span) -> tuple[int, int]:
    return span.start_line, span.end_line


class _NestedDefinitionStripper(cst.CSTTransformer):
    """Remove nested function/class definitions from a compound statement."""

    def leave_FunctionDef(self, original_node, updated_node):
        return cst.RemovalSentinel.REMOVE

    def leave_ClassDef(self, original_node, updated_node):
        return cst.RemovalSentinel.REMOVE

    def leave_IndentedBlock(self, original_node, updated_node):
        if not updated_node.body:
            return updated_node.with_changes(
                body=[cst.SimpleStatementLine([cst.Pass()])]
            )
        return updated_node


class _Collector(cst.CSTVisitor):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, module: str, relative_path: str, observation: Observation):
        self.module = module
        self.file = relative_path
        self.observation = observation
        self.facts: list[Fact] = []
        self.gaps: list[Gap] = []
        # (qname, start_line, end_line) for every definition, so a comment can
        # be attributed to the innermost symbol containing it.
        self.spans: list[tuple[str, int, int]] = []
        self.scope: list[str] = []
        # A method body's `if` belongs to that method, not to the module.
        self.enclosing: list[str] = [module]
        # Anonymous expressions are numbered within their enclosing symbol, so
        # the name is stable under line shifts. Reset per symbol, not per file.
        self._anonymous: dict[str, int] = {}
        # Python permits several definitions with the same qualified name
        # (most commonly a property getter/setter pair, but also conditional
        # compatibility definitions).  The role plus this occurrence number
        # gives downstream code a stable, non-line-based identity.
        self._definition_counts: dict[tuple[str, str, str], int] = {}
        self._scope_kinds: list[str] = []

    # ---- helpers ---------------------------------------------------------

    def _span(self, node) -> Span:
        position = self.get_metadata(PositionProvider, node)
        return Span(
            file=self.file,
            start_line=position.start.line,
            end_line=position.end.line,
            decorated_start_line=self._decorated_start(node),
        )

    def _decorated_start(self, node) -> int | None:
        """First line of a definition including its decorators.

        The definition span starts at ``def``/``class``; decorator lines sit
        above it.  Stage 0 needs them so a decorator-only hunk maps to the
        decorated definition instead of falling outside every span.
        """
        decorators = getattr(node, "decorators", ())
        if not decorators:
            return None
        return self.get_metadata(PositionProvider, decorators[0]).start.line

    def _emit(self, kind: FactKind, subject: str, span: Span, **attrs) -> None:
        self.facts.append(
            Fact(
                kind=kind,
                subject=Symbol(qname=subject, span=span),
                relation=kind.value,
                attrs={k: str(v) for k, v in attrs.items() if v not in (None, "")},
                confidence="definite",   # syntax is not a guess
                observations=(self.observation,),
            )
        )

    def _semantic_body_hash(self, body: str, subject: str, span: Span) -> str:
        """Hash a body or record that only its source representation is usable."""
        value = semantic_hash(body)
        if value is not None:
            return value
        self.gaps.append(Gap(
            tool=NAME,
            kinds=(FactKind.DEFINES,),
            scope=subject,
            severity="degraded",
            reason=(
                f"semantic body hash could not be parsed at "
                f"{span.file}:{span.start_line}; source hash remains available"
            ),
        ))
        return "UNPARSEABLE"

    @staticmethod
    def _code(node) -> str:
        return cst.Module(body=[]).code_for_node(node)

    def _anonymous_name(self, tag: str) -> str:
        """`where.<lambda#1>` -- positional, so it survives line shifts."""
        owner = self.enclosing[-1]
        key = f"{owner}|{tag}"
        index = self._anonymous.get(key, 0) + 1
        self._anonymous[key] = index
        return f"{owner}.<{tag}#{index}>"

    @staticmethod
    def _hash_text(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]

    @classmethod
    def _comments_hash(cls, source: str) -> str:
        """Hash comment text independently from whitespace-only formatting."""
        comments: list[str] = []
        try:
            tokens = tokenize.generate_tokens(io.StringIO(source).readline)
            comments = [token.string.strip() for token in tokens
                        if token.type == tokenize.COMMENT]
        except (IndentationError, tokenize.TokenError):
            # Parsing the definition already succeeded in LibCST.  If Python's
            # tokenizer still rejects a fragment, retain an explicit stable
            # fallback rather than turning formatting into a comment change.
            comments = []
        return cls._hash_text("\n".join(comments))

    def _definition_identity_attrs(self, qname: str, kind: str, role: str) -> dict[str, str]:
        key = (qname, kind, role)
        occurrence = self._definition_counts.get(key, 0)
        self._definition_counts[key] = occurrence + 1
        return {
            "module": self.module,
            "lexical_container": self.enclosing[-1],
            "definition_kind": kind,
            "definition_role": role,
            "definition_occurrence": str(occurrence),
        }

    def _function_role(self, node: cst.FunctionDef) -> str:
        decorators = [self._code(d.decorator).strip() for d in node.decorators]
        for decorator in decorators:
            if decorator.endswith(".setter"):
                return "property_setter"
            if decorator.endswith(".deleter"):
                return "property_deleter"
            if decorator.endswith(".getter"):
                return "property_getter"
        terminal = {item.rsplit(".", 1)[-1] for item in decorators}
        if terminal & {"property", "cached_property"}:
            return "property_getter"
        if "classmethod" in terminal:
            return "classmethod"
        if "staticmethod" in terminal:
            return "staticmethod"
        if self._scope_kinds and self._scope_kinds[-1] == "class":
            return "method"
        if self._scope_kinds:
            return "nested_function"
        return "function"

    def _direct_suite_code(self, suite: cst.BaseSuite) -> str:
        """Render direct suite statements, excluding nested definitions.

        A class fingerprint must not change merely because one method body
        changed.  Nested definitions receive their own records; direct class
        assignments and executable statements remain here.
        """
        statements = getattr(suite, "body", ())
        rendered = []
        for statement in statements:
            if isinstance(statement, (cst.FunctionDef, cst.ClassDef)):
                continue
            # Definitions nested in ``if``/``try``/``with`` blocks of the class
            # body are still class members with their own records.  Remove
            # them here so a method edit under ``if X:`` does not look like a
            # direct class-body edit.
            stripped = statement.visit(_NestedDefinitionStripper())
            if isinstance(stripped, cst.RemovalSentinel):
                continue
            rendered.append(self._code(stripped))
        return "".join(rendered) or "pass\n"

    # ---- definitions -----------------------------------------------------

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        qname = scoped_qname(self.module, self.scope, node.name.value)
        body = self._code(node.body)
        direct_body = self._direct_suite_code(node.body)
        span = self._span(node)
        identity = self._definition_identity_attrs(qname, "class", "class")
        decorators = ",".join(sorted(self._code(d.decorator).strip()
                                     for d in node.decorators))
        bases = ",".join(sorted(self._code(b.value).strip() for b in node.bases))
        keywords = ",".join(sorted(
            f"{item.keyword.value if item.keyword else '**'}="
            f"{self._code(item.value).strip()}"
            for item in node.keywords
        ))
        documentation = node.get_docstring(clean=False) or ""
        self._emit(
            FactKind.DEFINES, qname, span,
            symbol_type="class",
            **identity,
            bases=bases,
            keywords=keywords,
            decorators=decorators,
            header_hash=self._hash_text("|".join((bases, keywords, decorators))),
            documentation_hash=self._hash_text(documentation),
            comments_hash=self._comments_hash(direct_body),
            semantic_direct_body_hash=self._semantic_body_hash(
                direct_body, qname, span
            ),
            source_direct_body_hash=source_hash(direct_body),
            semantic_body_hash=self._semantic_body_hash(body, qname, span),
            source_body_hash=source_hash(body),
        )
        self.spans.append((qname, span.start_line, span.end_line))
        self.scope.append(node.name.value)
        self.enclosing.append(qname)
        self._scope_kinds.append("class")
        return True

    def leave_ClassDef(self, node: cst.ClassDef) -> None:
        self.scope.pop()
        self.enclosing.pop()
        self._scope_kinds.pop()

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        qname = scoped_qname(self.module, self.scope, node.name.value)
        body = self._code(node.body)
        span = self._span(node)
        params = node.params
        role = self._function_role(node)
        symbol_type = "async_function" if node.asynchronous else "function"
        identity = self._definition_identity_attrs(qname, "function", role)

        names, defaults = [], []
        for group in (params.posonly_params, params.params, params.kwonly_params):
            for parameter in group:
                names.append(parameter.name.value)
                if parameter.default is not None:
                    defaults.append(
                        f"{parameter.name.value}={self._code(parameter.default).strip()}"
                    )
        if params.star_arg and isinstance(params.star_arg, cst.Param):
            names.append("*" + params.star_arg.name.value)
        if params.star_kwarg:
            names.append("**" + params.star_kwarg.name.value)

        decorators = ",".join(sorted(self._code(d.decorator).strip()
                                     for d in node.decorators))
        returns = self._code(node.returns.annotation).strip() if node.returns else ""
        signature_source = "|".join((
            "async" if node.asynchronous else "sync",
            self._code(node.params).strip(),
            returns,
        ))
        documentation = node.get_docstring(clean=False) or ""
        self._emit(
            FactKind.DEFINES, qname, span,
            symbol_type=symbol_type,
            **identity,
            params=",".join(names),
            defaults=",".join(defaults),
            returns=returns,
            decorators=decorators,
            signature_hash=self._hash_text(signature_source),
            decorators_hash=self._hash_text(decorators),
            documentation_hash=self._hash_text(documentation),
            comments_hash=self._comments_hash(body),
            semantic_body_hash=self._semantic_body_hash(body, qname, span),
            source_body_hash=source_hash(body),
        )
        self.spans.append((qname, span.start_line, span.end_line))
        self.scope.append(node.name.value)
        self.enclosing.append(qname)
        self._scope_kinds.append("function")
        return True

    def leave_FunctionDef(self, node: cst.FunctionDef) -> None:
        self.scope.pop()
        self.enclosing.pop()
        self._scope_kinds.pop()

    # ---- expression-level definitions ------------------------------------

    def visit_Lambda(self, node: cst.Lambda) -> bool:
        """A lambda is a definition too, even without a name.

        xarray-6461 turned on exactly this: both patches rewrote a lambda
        body, and without this fact the two arms looked identical.
        """
        qname = self._anonymous_name("lambda")
        body = self._code(node.body)
        span = self._span(node)
        params = node.params
        names = [p.name.value
                 for group in (params.posonly_params, params.params,
                               params.kwonly_params)
                 for p in group]
        identity = self._definition_identity_attrs(qname, "lambda", "lambda")
        self._emit(
            FactKind.DEFINES, qname, span,
            symbol_type="lambda",
            **identity,
            params=",".join(names),
            # A lambda body is an expression that may span lines (black wraps
            # long ones inside the caller's parentheses).  Out of those
            # parentheses the text no longer parses, so restore them;
            # parentheses do not appear in the AST, so one-line lambdas hash
            # exactly as before.
            semantic_body_hash=self._semantic_body_hash(f"({body})", qname, span),
            source_body_hash=source_hash(body),
        )
        self.spans.append((qname, *_span_lines(span)))
        self.enclosing.append(qname)
        return True

    def leave_Lambda(self, node: cst.Lambda) -> None:
        self.enclosing.pop()

    # ---- control flow ----------------------------------------------------

    def visit_If(self, node: cst.If) -> bool:
        self._branch(node.test, "if")
        return True

    def visit_While(self, node: cst.While) -> bool:
        self._branch(node.test, "while")
        return True

    def visit_IfExp(self, node: cst.IfExp) -> bool:
        """`A if cond else B` is a branch, even though it is not an If node.

        The xarray-6461 candidate added one; gold did not. Without this the
        two deltas were indistinguishable.
        """
        self._branch(node.test, "ifexp")
        return True

    def _branch(self, test, keyword: str) -> None:
        raw = self._code(test)
        self._emit(
            FactKind.BRANCHES_ON, self.enclosing[-1], self._span(test),
            keyword=keyword,
            condition=normalise_condition(raw),
            operators=condition_operators(raw),
        )

    # ---- exceptions ------------------------------------------------------

    def visit_Raise(self, node: cst.Raise) -> bool:
        exception = ""
        if node.exc is not None:
            expression = node.exc
            if isinstance(expression, cst.Call):
                expression = expression.func
            exception = self._code(expression).strip()
        self._emit(
            FactKind.RAISES, self.enclosing[-1], self._span(node),
            exception=exception or "re-raise",
        )
        return True

    def visit_ExceptHandler(self, node: cst.ExceptHandler) -> bool:
        caught = self._code(node.type).strip() if node.type is not None else ""
        self._emit(
            FactKind.CATCHES, self.enclosing[-1], self._span(node),
            caught=caught or "BARE",
            is_bare="true" if node.type is None else "false",
        )
        return True


# --------------------------------------------------------------------------
# the extractor
# --------------------------------------------------------------------------

class LibCSTExtractor:
    """Structure facts.  Never raises; a bad file becomes a Gap."""

    name = NAME

    def __init__(self):
        import importlib.metadata as metadata
        # The library version alone does not identify the extractor: editing
        # this module (or naming.py) changes the facts it emits, so cached
        # evidence must be invalidated too.
        self.version = f"{metadata.version('libcst')}+src{_extractor_source_hash()}"
        self._observation = Observation(tool=NAME, tool_version=self.version)

    def capabilities(self, profile) -> dict[FactKind, Capability]:
        """What can we see in THIS repository?

        Structure facts are always full for Python source.  But if the repo
        has compiled extensions, whole subsystems are invisible to us -- so we
        say `partial` rather than pretending otherwise.
        """
        has_compiled = bool(getattr(profile, "opaque_extensions", []))
        level: Capability = "partial" if has_compiled else "full"
        return {
            FactKind.DEFINES: level,
            FactKind.BRANCHES_ON: level,
            FactKind.RAISES: level,
            FactKind.CATCHES: level,
        }

    def run(self, root, profile, only_files: Iterable[str] | None = None) -> ExtractorResult:
        started = time.time()
        root = Path(root)
        result = ExtractorResult()

        files = self._files(root, profile, only_files)
        prefixes = strip_prefixes(list(profile.package_roots))

        # A profile whose package_roots match nothing produces zero facts and
        # looks like a clean run.  Found for real on psf/requests, whose
        # package moved to src/requests: the extractor reported success with
        # 0 facts and nothing complained.  Never let that pass quietly.
        if not files and only_files is None:
            missing = [r for r in profile.package_roots if not (root / r).is_dir()]
            result.gaps.append(Gap(
                tool=NAME,
                kinds=(FactKind.DEFINES, FactKind.BRANCHES_ON,
                       FactKind.RAISES, FactKind.CATCHES),
                scope=".",
                severity="absent",
                reason=(
                    f"no .py files found. package_roots={profile.package_roots}"
                    + (f"; these do not exist in the tree: {missing}" if missing else "")
                    + f"; skip_dirs={profile.skip_dirs}. Fix the {profile.repo} profile."
                ),
            ))
            result.seconds = time.time() - started
            return result

        for path in files:
            result.files_seen += 1
            relative = path.relative_to(root).as_posix()
            try:
                self._one_file(path, relative, result, prefixes)
            except Exception as exc:                       # noqa: BLE001
                result.files_failed += 1
                result.gaps.append(Gap(
                    tool=NAME,
                    kinds=(FactKind.DEFINES, FactKind.BRANCHES_ON,
                           FactKind.RAISES, FactKind.CATCHES),
                    scope=relative,
                    severity="absent",
                    reason=f"{type(exc).__name__}: {exc}"[:200],
                ))

        # Compiled sources we can never read.  Declared once per file, so the
        # health report can say WHERE the evidence stops rather than leaving
        # a silent hole.
        for path in self._opaque(root, profile):
            result.gaps.append(Gap(
                tool=NAME,
                kinds=(FactKind.DEFINES, FactKind.BRANCHES_ON,
                       FactKind.RAISES, FactKind.CATCHES),
                scope=path,
                severity="absent",
                reason=f"compiled source ({Path(path).suffix}) -- not readable by any "
                       "Python analyser; evidence chains end here",
            ))

        result.seconds = time.time() - started
        return result

    # ---- internals -------------------------------------------------------

    def _one_file(self, path: Path, relative: str, result: ExtractorResult,
                  prefixes: list[str]) -> None:
        source = path.read_text(encoding="utf-8", errors="replace")
        wrapper = MetadataWrapper(cst.parse_module(source), unsafe_skip_copy=True)
        module = module_qname(relative, prefixes)
        collector = _Collector(module, relative, self._observation)
        wrapper.visit(collector)
        result.facts.extend(collector.facts)
        result.gaps.extend(collector.gaps)

        # Spans and module names are kept so the patch-scoped comment pass can
        # attribute a comment to the innermost symbol containing it, without
        # re-parsing. Comments themselves are NOT collected here: a whole-repo
        # pass produced 710 comment facts on requests alone, nearly doubling
        # the fact set for two rows that mattered.
        result.spans_by_file[relative] = collector.spans
        result.module_by_file[relative] = module

    @staticmethod
    def _files(root: Path, profile, only_files) -> list[Path]:
        if only_files is not None:
            return [root / f for f in only_files
                    if (root / f).is_file() and f.endswith(".py")]
        from input.profile import iter_files
        return iter_files(root, [".py"], profile.skip_dirs, profile.package_roots)

    @staticmethod
    def _opaque(root: Path, profile) -> list[str]:
        opaque = list(getattr(profile, "opaque_extensions", []))
        if not opaque:
            return []
        from input.profile import iter_files
        return [
            p.relative_to(root).as_posix()
            for p in iter_files(root, opaque, profile.skip_dirs, profile.package_roots)
        ]
