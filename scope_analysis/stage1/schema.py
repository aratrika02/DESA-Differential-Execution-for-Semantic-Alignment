"""Strict records for Stage 1.  `extra="forbid"` everywhere: an unexpected
field is an error, not something silently carried along."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

STAGE1_SCHEMA_VERSION = "1"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IssueRecord(_Strict):
    """The only issue information Stage 1 receives."""
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str


IdentifierKind = Literal[
    "backtick", "code_block", "traceback_frame", "traceback_source", "dotted",
    "path", "option", "exception", "call", "keyword_argument", "snake_case",
    "camel_case", "capitalized",
]


class Identifier(_Strict):
    """A code-like token mined from the problem statement."""
    text: str                          # as written, e.g. "xr.where"
    name: str                          # last component, e.g. "where"
    kinds: list[IdentifierKind]
    offset: int                        # first character offset in the issue
    strength: Literal["strong", "weak"]
    resolution: Literal["resolved", "ambiguous", "unresolved", "not_searched"] = "not_searched"
    matches: list[str] = Field(default_factory=list)   # stable ids
    literal_hits: int = 0
    # Every occurrence is a field declaration in a class the reporter wrote
    # for their example (e.g. `price = models.PositiveIntegerField()`).
    example_definition_only: bool = False


class RetrievalReason(_Strict):
    signal: Literal[
        "exact_qname", "name_match", "source_line_match", "traceback_frame",
        "string_literal", "attribute_reference", "parameter_name", "lexical", "path",
        "structural_property_pair", "structural_container", "structural_override",
        "structural_member", "structural_reference", "structural_parent",
        "structural_inherited", "in_title", "variable_class_hint",
        "codeql_caller", "codeql_callee", "codeql_upstream",
    ]
    detail: str
    weight: float


class SourceExcerpt(_Strict):
    file: str
    start_line: int
    end_line: int
    text: str
    truncated: bool


class Candidate(_Strict):
    stable_id: str
    qname: str
    kind: str
    role: str
    file: str
    start_line: int
    end_line: int
    public: bool
    score: float
    reasons: list[RetrievalReason]
    source: SourceExcerpt | None = None


class RetrievalLimits(_Strict):
    max_candidates: int = 40
    max_lines_per_excerpt: int = 80
    max_total_excerpt_chars: int = 60000
    max_matches_per_identifier: int = 12
    min_lexical_tokens: int = 2


class Retrieval(_Strict):
    schema_version: str = STAGE1_SCHEMA_VERSION
    instance_id: str
    repo: str
    base_commit: str
    problem_statement_sha256: str
    identifiers: list[Identifier]
    aliases: dict[str, str] = Field(default_factory=dict)   # import aliases seen in the issue
    source_lines: list[str] = Field(default_factory=list)   # code lines searched verbatim
    candidates: list[Candidate]
    limits: RetrievalLimits
    stats: dict[str, int]
    codeql_status: str = "not_run"


# --------------------------------------------------------------------------
# Stage 1.1 -- issue-only specification
# --------------------------------------------------------------------------

SECTION_PREFIX = {
    "observed_failures": "FAIL",
    "requirements": "REQ",
    "triggers": "TRIG",
    "expected_outcomes": "OUT",
    "preservation_requirements": "PRES",
    "exclusions": "EXCL",
    "examples": "EX",
}

ComponentKind = Literal[
    "function", "method", "class", "module", "attribute", "property", "option",
    "parameter", "exception", "file", "command", "concept",
]


class SpecItem(_Strict):
    id: str
    statement: str
    evidence_quotes: list[str] = Field(default_factory=list)
    explicitness: Literal["explicit", "inferred"]
    inference_basis: str | None = None


class NamedComponent(_Strict):
    text: str
    kind: ComponentKind
    evidence_quote: str


class Ambiguity(_Strict):
    id: str
    question: str
    evidence_quotes: list[str] = Field(default_factory=list)


class RejectedItem(_Strict):
    section: str
    item: dict
    reasons: list[str]


class SpecProvenance(_Strict):
    prompt_version: str
    model: str
    reasoning_effort: str | None
    prompt_sha256: str
    response_sha256: str
    cached: bool
    repaired: bool
    quotes_checked: int
    quotes_rejected: int


class IssueSpec(_Strict):
    schema_version: str = STAGE1_SCHEMA_VERSION
    instance_id: str
    problem_statement_sha256: str
    summary: str
    observed_failures: list[SpecItem] = Field(default_factory=list)
    requirements: list[SpecItem] = Field(default_factory=list)
    triggers: list[SpecItem] = Field(default_factory=list)
    expected_outcomes: list[SpecItem] = Field(default_factory=list)
    preservation_requirements: list[SpecItem] = Field(default_factory=list)
    exclusions: list[SpecItem] = Field(default_factory=list)
    examples: list[SpecItem] = Field(default_factory=list)
    named_components: list[NamedComponent] = Field(default_factory=list)
    ambiguities: list[Ambiguity] = Field(default_factory=list)
    rejected: list[RejectedItem] = Field(default_factory=list)
    provenance: SpecProvenance


# --------------------------------------------------------------------------
# Stage 1.5-1.7 -- grounding and the expected-scope model
# --------------------------------------------------------------------------

ScopeRole = Literal[
    "likely_implementation",   # base code directly responsible for the behaviour
    "allowed_supporting",      # nearby code a valid fix may reasonably need to touch
    "entry_point",             # public API through which the behaviour is reached
    "protected",               # implements behaviour the issue says must not change
    "symptom_site",            # where the failure surfaces, probably not its cause
]
Relationship = Literal[
    "implements", "controls_trigger", "produces_state", "consumes_state",
    "entry_point", "raises_symptom", "helper", "preserves",
]
Confidence = Literal["definite", "possible", "weak"]


class Mapping(_Strict):
    stable_id: str
    qname: str
    role: ScopeRole
    relationship: Relationship
    confidence: Confidence
    reason: str
    evidence: SourceExcerpt | None = None
    definition_role: str                       # method, property_getter, property_setter, ...
    named_in_issue: bool = False               # the issue names this exact symbol
    # `definite` comes only from code evidence: the issue's own traceback
    # passes through this definition and it is mapped as a symptom site.
    confidence_source: Literal["issue_traceback", "model"] = "model"


class ItemGrounding(_Strict):
    item_id: str
    mappings: list[Mapping] = Field(default_factory=list)
    unresolved_reason: str | None = None


class AlternativeOption(_Strict):
    label: str
    stable_ids: list[str]
    rationale: str


class Alternative(_Strict):
    item_id: str
    options: list[AlternativeOption]


class NamedSymbol(_Strict):
    text: str
    stable_id: str
    qname: str
    definition_role: str


class GroundingProvenance(_Strict):
    prompt_version: str
    model: str
    reasoning_effort: str | None
    prompt_sha256: str
    response_sha256: str
    cached: bool
    repaired: bool
    issue_spec_sha256: str
    retrieval_sha256: str


class Grounding(_Strict):
    schema_version: str = STAGE1_SCHEMA_VERSION
    instance_id: str
    named_symbols: list[NamedSymbol]
    items: list[ItemGrounding]
    alternatives: list[Alternative] = Field(default_factory=list)
    rejected: list[RejectedItem] = Field(default_factory=list)
    notes: str = ""
    provenance: GroundingProvenance


class ScopeEntry(_Strict):
    stable_id: str
    qname: str
    definition_role: str
    named_in_issue: bool
    file: str
    start_line: int
    end_line: int
    public: bool
    item_ids: list[str]
    relationships: list[str]
    confidence: Confidence
    reasons: list[str]


class ConditionalChange(_Strict):
    """A location that is both a place to implement the change and protected:
    it may change for the issue's trigger, and must keep its other behaviour."""
    stable_id: str
    qname: str
    definition_role: str
    change_allowed_for: list[str]      # item ids of the implementation mappings
    trigger_items: list[str]           # TRIG-* ids linked to this location
    must_preserve: list[str]           # item ids of the protected mappings
    trigger_clear: bool
    note: str


class ExpectedScope(_Strict):
    schema_version: str = STAGE1_SCHEMA_VERSION
    instance_id: str
    repo: str
    base_commit: str
    policy: str
    summary: str
    required_behaviors: list[SpecItem]
    trigger_conditions: list[SpecItem]
    preservation_requirements: list[SpecItem]
    observed_failures: list[SpecItem]
    named_symbols: list[NamedSymbol]
    required_surfaces: list[ScopeEntry]
    likely_implementation_locations: list[ScopeEntry]
    allowed_supporting_scope: list[ScopeEntry]
    protected_scope: list[ScopeEntry]
    symptom_sites: list[ScopeEntry]
    conditional_changes: list[ConditionalChange] = Field(default_factory=list)
    alternative_implementation_locations: list[Alternative]
    unresolved_requirements: list[dict]
    ambiguities: list[Ambiguity]
    coverage: dict
    provenance: dict
