"""Data models for the input layer (Stages 0-2).

Three models live here:

    Instance  what we are analysing            (Stage 0)
    Profile   how to treat this repository     (Stage 1)
    Arm       one of the three source trees    (Stage 2)

The models are deliberately strict.  `extra="forbid"` means that passing an
unexpected field raises instead of being silently ignored.  That is what
enforces the test-patch firewall: `Instance(**row)` on a raw SWE-bench row
will fail loudly rather than quietly carrying `test_patch` along.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ArmName = Literal["base", "gold", "candidate"]

# Fields from the SWE-bench row that must never reach the analysis layer.
# `test_patch` tells us which tests the real fix makes pass.  If that ever
# reaches an analyser or an LLM judge, the experiment is worthless.
FORBIDDEN_DATASET_FIELDS = frozenset(
    {
        "test_patch",
        "FAIL_TO_PASS",
        "PASS_TO_PASS",
        "environment_setup_commit",
    }
)


class Instance(BaseModel):
    """One SWE-bench Verified instance plus one candidate patch.

    Everything the input layer needs, and nothing else.  Note the absence of
    `test_patch` and the pass/fail test lists -- see FORBIDDEN_DATASET_FIELDS.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    instance_id: str
    repo: str
    base_commit: str
    gold_patch: str
    candidate_patch: str
    candidate_submission: str
    problem_statement: str = ""

    @field_validator("base_commit")
    @classmethod
    def _commit_looks_like_a_sha(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 7 or not all(c in "0123456789abcdefABCDEF" for c in value):
            raise ValueError(f"base_commit does not look like a git sha: {value!r}")
        return value

    @field_validator("gold_patch", "candidate_patch")
    @classmethod
    def _patch_is_a_diff(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("patch is empty")
        if "diff --git" not in value and not value.lstrip().startswith("---"):
            raise ValueError("patch does not look like a unified diff")
        return value

    @property
    def repo_slug(self) -> str:
        """`django/django` -> `django__django`, matching SWE-bench naming."""
        return self.repo.replace("/", "__")


class PublicApiPolicy(BaseModel):
    """What counts as a public entry point in this repository.

    This is a research decision, not a technical detail, which is why it lives
    in a config file you can point at rather than inside a query.  For Django,
    methods with a leading underscore still define behaviour users rely on.
    """

    model_config = ConfigDict(extra="forbid")

    include_exported_symbols: bool = True   # listed in __all__
    include_public_methods: bool = True     # no leading underscore
    include_issue_named_symbols: bool = True  # named in the problem statement


class Profile(BaseModel):
    """Per-repository settings.  One YAML file per repo, hand-checked."""

    model_config = ConfigDict(extra="forbid")

    repo: str
    package_roots: list[str] = Field(min_length=1)

    # Which files count when fingerprinting the tree.  Deliberately WIDER than
    # what we analyse: a gold patch that touches only a .pyi must still change
    # the fingerprint, or the layer will think the patch failed to apply.
    hash_extensions: list[str] = [".py", ".pyi"]

    # Files written in another language.  Python analysers cannot read these,
    # so evidence trails stop here.  Recorded as `absent` gaps later, not as
    # "nothing found".
    opaque_extensions: list[str] = []

    # Documentation, examples, and the repo's own test suite.  Noise.
    skip_dirs: list[str] = []

    public_api_policy: PublicApiPolicy = PublicApiPolicy()
    notes: str = ""

    @model_validator(mode="after")
    def _opaque_must_be_hashed(self) -> "Profile":
        missing = sorted(set(self.opaque_extensions) - set(self.hash_extensions))
        if missing:
            raise ValueError(
                "every opaque extension must also be in hash_extensions "
                f"(missing: {missing}). We do not analyse these files, but a "
                "patch touching one must still change the tree fingerprint."
            )
        return self

    @field_validator("hash_extensions", "opaque_extensions")
    @classmethod
    def _extensions_start_with_dot(cls, value: list[str]) -> list[str]:
        bad = [e for e in value if not e.startswith(".")]
        if bad:
            raise ValueError(f"extensions must start with a dot: {bad}")
        return sorted(set(value))


class Arm(BaseModel):
    """One of the three source trees.

    `source_hash` is a content fingerprint of the tree.  `files_changed` comes
    from git, not from the fingerprint -- we check patch application two
    independent ways on purpose.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: ArmName
    path: Path
    source_hash: str
    files_changed: tuple[str, ...] = ()
    patch_sha256: str | None = None
    # "strict" or "recount" (see git_ops.apply_patch); None for the base arm.
    patch_apply_method: str | None = None
    file_count: int = 0

    def short_hash(self) -> str:
        return self.source_hash[:12]
