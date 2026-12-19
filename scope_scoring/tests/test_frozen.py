"""The Stage 4 (scope scoring) judge prompt must not change silently.

Frozen before the 20-instance labelled run (docs/scope_scoring_plan.md). If this
fails you changed the prompt, the UNITS block, the unit rules or the Stage 3
packet it renders. Change it only to fix a crash or a broken output format:
bump PAIR_VERSION, record why in the plan, and update the hash here.
"""

import hashlib

from scope_scoring.prompt import PAIR_SYSTEM, PAIR_VERSION, build_pair_prompt, build_repair_prompt
from scope_scoring.tests.test_scope_scoring import _edit, _issue, _patch
from scope_scoring.units import build_units

FROZEN = {
    "scope-pair-v2": "a260c336568cfcf2130626f7224834f77829b5ed1b42e5c03bb08c0ae3a621e0",
}


def frozen_text() -> str:
    issue = _issue()
    gold = _patch([_edit("E1", "m.C.f"), _edit("E2", "m.D.g", "connected", "unconditional")],
                  reached={"REQ-1": ["E1"]})
    gold["contracts"] = [{"id": "C1", "kind": "return_annotation_changed", "symbol": "m.D.g",
                          "detail": None, "public": True, "before": None, "after": "int",
                          "edit": "E2"}]
    patches = {"gold": gold,
               "candidate": _patch([_edit("E1", "m.C.f"), _edit("E2", "m.X.h", "outside_unlinked")],
                                   reached={"REQ-1": ["E1"]})}
    units = build_units(issue, patches)
    return (PAIR_SYSTEM
            + "".join(build_pair_prompt(issue, patches, units, order)
                      for order in (("gold", "candidate"), ("candidate", "gold")))
            + build_repair_prompt("P", "R", ["E"]))


def test_pair_prompt_is_frozen():
    assert PAIR_VERSION in FROZEN, f"{PAIR_VERSION} is not a frozen version"
    assert hashlib.sha256(frozen_text().encode()).hexdigest() == FROZEN[PAIR_VERSION]
