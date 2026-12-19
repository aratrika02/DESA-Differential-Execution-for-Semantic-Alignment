"""The judge step may read only the two Stage 3a summaries.

Uses the scope analyser's runtime firewall (an audit hook): while judging an
instance, opening anything else in the project -- the Stage 3 verdict
(scope_alignment.json), labels, patches, tests, the intent outputs -- raises.
The score step runs outside the firewall: it reads scope_alignment.json and
the labels only after every judge answer is saved.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scope_analysis.stage1.firewall import Firewall

from .units import ARMS


@dataclass
class ScoringFirewall(Firewall):
    stage_name = "Scope scoring (judge)"
    refusal = "the scope-scoring judge may read only the two patch summaries"

    def rules(self, root: Path, iid: str):
        scope = root / "outputs" / "scope" / iid
        return ([root / "cache" / "scope_scoring" / "llm", root / "outputs" / "scope_scoring" / iid,
                 root / "scope_scoring"],
                [scope / arm / "scope_summary.json" for arm in ARMS], [])
