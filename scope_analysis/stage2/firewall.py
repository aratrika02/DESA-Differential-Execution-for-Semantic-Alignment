"""Runtime firewall for Stage 2: one patch, profiled on its own.

While profiling arm A (gold or candidate) of instance ID, the process may read:

    work/ID/base/                         the unpatched tree
    work/ID/A/                            this patch's tree
    outputs/static/ID/base/libcst_*       base structure facts
    outputs/static/ID/base/meta.json
    outputs/static/ID/A/                  this patch's Stage 0 evidence
    outputs/scope/ID/A/                   this patch's Stage 2 output
    input/profiles/, logs/scope/          profiles, readable logs
    the project's own source packages

Refused: the other arm's tree and evidence, the issue (cache/scope), every
Stage 1 output (outputs/scope/ID/*.json: issue spec, retrieval, grounding,
expected scope), `input_manifest.json`, the dataset cache and test results.
A profile therefore cannot depend on the other patch, on the issue, or on
what Stage 1 expects -- which is what makes the swap test meaningful.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..stage1.firewall import Firewall, FirewallViolation  # noqa: F401  (re-export)

ARMS = ("gold", "candidate")


@dataclass
class PatchFirewall(Firewall):
    arm: str = ""

    stage_name = "Stage 2"
    refusal = ("a patch profile may use only the base tree and this patch's own "
               "evidence -- not the other patch, the issue, or Stage 1")

    def rules(self, root: Path, iid: str):
        if self.arm not in ARMS:
            raise ValueError(f"arm must be one of {ARMS}, not {self.arm!r}")
        static = root / "outputs" / "static" / iid
        return (
            [root / "work" / iid / "base", root / "work" / iid / self.arm,
             static / self.arm, root / "outputs" / "scope" / iid / self.arm,
             root / "input" / "profiles", root / "logs" / "scope"],
            [static / "base" / "libcst_facts.json", static / "base" / "libcst_gaps.json",
             static / "base" / "meta.json"],
            [],
        )
