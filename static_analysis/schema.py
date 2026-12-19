"""Stage 3 -- the data model.

Every analyser writes into these shapes.  Nothing downstream knows which tool
produced what, which is what lets you add or drop an analyser without touching
the differ, the scoper, or the report.

Three record types:

    Fact    something an analyser observed        "A calls B"
    Gap     something an analyser could NOT see   "we cannot read Cython"
    Symbol  what a fact is about                  a qualified name

THE THREE RULES
---------------
1. Fact identity excludes anything that moves.
   Line numbers shift the moment a patch is applied.  If a span were part of
   identity, applying a patch would make EVERY fact in that file look
   different, and the comparison would be pure noise.

2. A gap is not a fact with low confidence.
   "We did not find A -> B" and "we could not analyse A's calls" are different
   statements.  Confidence is definite|possible.  Blindness is a Gap.

3. Gap severity distinguishes degraded from absent.
   Pyright returning Unknown means less confident (degraded).  A call entering
   a Cython extension means no evidence CAN exist (absent).  Averaging those
   together would let Stage 6 treat "a bit unsure" like "completely blind".
"""

from __future__ import annotations

import hashlib
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

# --------------------------------------------------------------------------
# vocabularies
# --------------------------------------------------------------------------

class FactKind(str, Enum):
    """What kind of observation this is.  One vocabulary for all analysers."""

    # structure (LibCST)
    DEFINES = "defines"

    # Comments and docstrings, as TEXT.
    #
    # Self-reported reasoning: a candidate comment like "# If table is a Table
    # instance, use its table name" is the agent's own account of what it
    # thought it was doing. Gold comments are the human's. Both are useful for
    # intent extraction, and neither is behaviour -- a comment can be stale,
    # wrong, or absent, so treat it as CLAIMED intent, never as evidence of
    # what the code does.
    #
    # Kept as its own kind, not folded into `defines`, so a downstream
    # consumer can include or exclude it wholesale per arm. That is what lets
    # the gold firewall stay a configuration choice rather than a rewrite.
    DOCUMENTS = "documents"
    BRANCHES_ON = "branches_on"
    RAISES = "raises"
    CATCHES = "catches"

    # file-level (no analyser needed -- comes from the patch itself)
    ADDS_FILE = "adds_file"
    REMOVES_FILE = "removes_file"

    # relations (CodeQL)
    CALLS = "calls"

    # What PRODUCED the value handed to argument N of a call.
    #
    # Added because django-14434's gold patch was invisible to every other
    # kind. It changed `table` from `Table(model._meta.db_table, quote_name)`
    # to `model._meta.db_table` -- same callee, same argument position, same
    # variable name at the call site, same set of names read. Nothing in the
    # vocabulary described the value itself, so the human's fix produced a
    # delta of zero while the candidate's produced three rows.
    #
    # `calls` says an edge exists. `may_flow_to` says a parameter reaches an
    # argument. Neither says what the argument was BUILT from, which is what a
    # fix that stops producing the wrong value actually changes.
    #
    # It also states the bug in the base arm: two callers of `_index_columns`
    # disagree about argument 0, one passing `Call:Table` and the other
    # `Attribute:db_table`. Gold makes them agree; the candidate does not.
    PASSES = "passes"

    READS = "reads"
    WRITES = "writes"
    CONTROLS = "controls"
    MAY_FLOW_TO = "may_flow_to"
    DEPENDS_ON = "depends_on"

    # NOTE the name.  Never "reachable_from".  What CodeQL finds is a path in
    # the call graph it was able to model -- not proof that the code executes.
    # Python's decorators, dynamic dispatch, registration and monkey-patching
    # make the stronger claim false.  This wording ends up in the paper.
    STATICALLY_REACHABLE_FROM = "statically_reachable_from"

    # types (Pyright)
    RETURNS_TYPE = "returns_type"
    PARAM_TYPE = "param_type"


# Facts whose subject is a repo-relative FILE PATH rather than a dotted
# qualified name.  Everything else uses qnames.
PATH_SUBJECT_KINDS = frozenset({FactKind.ADDS_FILE, FactKind.REMOVES_FILE})

Confidence = Literal["definite", "possible"]
# Deliberately NO "unavailable" here.  Blindness is a Gap, not a Fact.

Severity = Literal["degraded", "absent"]
# degraded : the analyser saw less than it wanted
# absent   : no evidence can exist here (Cython, C extension, parse failure)


# --------------------------------------------------------------------------
# records
# --------------------------------------------------------------------------

class Span(BaseModel):
    """Where in the source.  EVIDENCE ONLY -- never part of fact identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file: str          # repo-relative, POSIX separators
    start_line: int
    end_line: int
    # First decorator line of a decorated definition (LibCST spans start at
    # `def`/`class`).  A line number, so it lives here and never in `attrs`:
    # attrs are part of fact identity, and identity must not move when a
    # patch shifts lines.
    decorated_start_line: int | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_decorator_line(self, handler):
        data = handler(self)
        if data.get("decorated_start_line") is None:
            data.pop("decorated_start_line", None)
        return data


class Symbol(BaseModel):
    """What a fact is about.

    `qname` is the identity: `django.db.models.sql.compiler.SQLCompiler.as_sql`.
    For ADDS_FILE / REMOVES_FILE it holds a repo-relative path instead.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    qname: str
    span: Span | None = None

    @field_validator("qname")
    @classmethod
    def _qname_is_usable(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("qname must not be empty")
        if any(ch.isdigit() for ch in value.split(":")[-1]) and ":" in value:
            raise ValueError(
                f"qname looks like it embeds a location: {value!r}. "
                "Locations belong in `span`, never in the identity."
            )
        return value


class Observation(BaseModel):
    """Which tool saw this, and how.  Provenance -- not part of identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool: str
    tool_version: str
    query: str | None = None


class Fact(BaseModel):
    """One thing an analyser observed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: FactKind
    subject: Symbol
    object: Symbol | None = None
    relation: str = ""
    attrs: dict[str, str] = Field(default_factory=dict)

    # Dataflow route, for evidence.  NOT part of identity: the same logical
    # flow routed through a helper the patch renamed produces a different path
    # string, and that must not read as a behavioural difference.
    path: tuple[str, ...] | None = None

    confidence: Confidence = "possible"
    observations: tuple[Observation, ...] = ()

    # ---- identity --------------------------------------------------------

    def identity(self) -> tuple:
        """What makes two facts the same fact.

        Excluded on purpose: span, path, confidence, observations, fact_id.
        """
        return (
            self.kind.value,
            self.subject.qname,
            self.object.qname if self.object else None,
            self.relation,
            tuple(sorted(self.attrs.items())),
        )

    def identity_string(self) -> str:
        kind, subject, obj, relation, attrs = self.identity()
        rendered = ";".join(f"{k}={v}" for k, v in attrs)
        return f"{kind}|{subject}|{obj or ''}|{relation}|{rendered}"

    @property
    def fact_id(self) -> str:
        """Stable id derived from identity.

        Derived, not random: the same fact gets the same id in every arm, on
        every machine, in every run.  That is what lets you say "FL-3f2a1b is
        present in gold and absent in candidate" and have it mean something.
        """
        digest = hashlib.sha256(self.identity_string().encode("utf-8")).hexdigest()
        return f"{_ABBREV[self.kind]}-{digest[:10]}"

    def __hash__(self) -> int:
        return hash(self.identity())

    def with_span(self, span: Span | None) -> "Fact":
        return self.model_copy(update={"subject": self.subject.model_copy(update={"span": span})})


_ABBREV = {
    FactKind.DEFINES: "DEF", FactKind.DOCUMENTS: "DOC",
    FactKind.BRANCHES_ON: "BR", FactKind.RAISES: "RS",
    FactKind.CATCHES: "CT", FactKind.ADDS_FILE: "AF", FactKind.REMOVES_FILE: "RF",
    FactKind.CALLS: "CL", FactKind.PASSES: "PS",
    FactKind.READS: "RD", FactKind.WRITES: "WR",
    FactKind.CONTROLS: "CO", FactKind.MAY_FLOW_TO: "DF", FactKind.DEPENDS_ON: "DP",
    FactKind.STATICALLY_REACHABLE_FROM: "SR",
    FactKind.RETURNS_TYPE: "RT", FactKind.PARAM_TYPE: "PT",
}


class Gap(BaseModel):
    """Something an analyser could NOT see.

    `scope` is a qname or a repo-relative path.  A gap on a module covers the
    symbols inside it -- see GapIndex.

    `near_patch` is set later, once the changed symbols are known.  It is the
    difference between "143 unknown types somewhere in Django" (meaningless)
    and "unknown type at the exact expression the patch changed" (a finding).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool: str
    kinds: tuple[FactKind, ...]
    scope: str
    severity: Severity
    reason: str
    near_patch: bool = False

    @field_validator("kinds")
    @classmethod
    def _at_least_one_kind(cls, value):
        if not value:
            raise ValueError("a gap must name at least one affected fact kind")
        return value

    def covers(self, kind: FactKind, qname: str) -> bool:
        """Does this gap blind us to `kind` facts about `qname`?"""
        if kind not in self.kinds:
            return False
        if qname == self.scope:
            return True
        # a gap on a module covers everything inside it
        return qname.startswith(self.scope + ".") or qname.startswith(self.scope + "/")
