"""Runtime firewalls for Stage 3.

Summarising one patch (arm A) may read Stage 1's issue scope and arm A's own
Stage 2 profile -- nothing from the other patch, no trees, no tests:

    outputs/scope/ID/{expected_scope,issue_spec,issue_grounding,retrieval}.json
    outputs/scope/ID/A/                      this patch's profile and summary

The judge reads only the two finished summaries (which already contain the
issue scope) and writes the alignment result; its model cache lives in
cache/scope/llm.  Neither step can see test outcomes, the dataset, patch
text, or the intent analyser.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..stage1.firewall import Firewall, FirewallViolation  # noqa: F401  (re-export)

ARMS = ("gold", "candidate")
STAGE1_FILES = ("expected_scope.json", "issue_spec.json", "issue_grounding.json",
                "retrieval.json")


@dataclass
class SummaryFirewall(Firewall):
    arm: str = ""

    stage_name = "Stage 3 (summary)"
    refusal = ("a patch summary may use Stage 1's issue scope and this patch's own "
               "Stage 2 profile only")

    def rules(self, root: Path, iid: str):
        if self.arm not in ARMS:
            raise ValueError(f"arm must be one of {ARMS}, not {self.arm!r}")
        scope = root / "outputs" / "scope" / iid
        return ([scope / self.arm, root / "input" / "profiles", root / "logs" / "scope"],
                [scope / name for name in STAGE1_FILES], [])


@dataclass
class JudgeFirewall(Firewall):
    stage_name = "Stage 3 (judge)"
    refusal = "the judge may read only the two patch summaries"

    def rules(self, root: Path, iid: str):
        scope = root / "outputs" / "scope" / iid
        return ([root / "cache" / "scope" / "llm", root / "input" / "profiles",
                 root / "logs" / "scope"],
                [scope / arm / "scope_summary.json" for arm in ARMS]
                + [scope / "scope_alignment.json"], [])
