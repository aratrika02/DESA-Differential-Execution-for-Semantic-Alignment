"""Frozen prompts must not change silently.

If this fails you edited a frozen prompt. Prompts are frozen before the
20-instance run (docs/intent_scoring_plan.md): change one only to fix a crash
or a broken output format, bump its version, record why in the plan, and
update the hash here.
"""

import hashlib

from intent_scoring.prompt import (
    SPEC_SYSTEM, SPEC_VERSION, build_spec_prompt, build_spec_repair_prompt,
)

FROZEN = {
    # "intent-spec-v5": "508e3fa4a6d27450e8181361cd5d8a6d39cd94810871b50cc9723093d993eb34",
    "intent-spec-v6": "8a16a9921a3fa4ad12482f4a399b9602db3aeae067f78337bad0495fcfcc4136",
}


def test_spec_prompt_is_frozen():
    text = SPEC_SYSTEM + build_spec_prompt("<ISSUE>") + build_spec_repair_prompt("P", "R", ["E"])
    assert SPEC_VERSION in FROZEN, f"{SPEC_VERSION} is not a frozen version"
    assert hashlib.sha256(text.encode()).hexdigest() == FROZEN[SPEC_VERSION]


from intent_scoring.grade_prompt import (
    GRADE_SYSTEM, GRADE_VERSION, QUOTE_REPAIR_SYSTEM, build_grade_prompt,
    build_grade_repair_prompt, build_quote_repair_prompt,
)

GRADE_FROZEN = {
    # "intent-grade-v2": "0212a9a8e8dec760a0a3ff50e52337e304de559e83c528a96ede0479d55563db",
    "intent-grade-v3": "da044ed76766f48c06c70eda66a750cd1eaf557ee0a72fd19c5103716d489ce6",
}


def test_grade_prompts_are_frozen():
    items = [{"id": "FIX-1", "type": "FIX", "expects": "change", "statement": "S"},
             {"id": "AMB-1", "type": "AMB", "expects": "compare", "statement": "Q",
              "options": ["a", "b"]}]
    text = (GRADE_SYSTEM + build_grade_prompt("<ISSUE>", items, "<INTENT>")
            + build_grade_repair_prompt("P", "R", ["E"]) + QUOTE_REPAIR_SYSTEM
            + build_quote_repair_prompt("<INTENT>", [{"path": "items.FIX-1", "original": "o",
                                                      "reason": "r"}]))
    assert GRADE_VERSION in GRADE_FROZEN, f"{GRADE_VERSION} is not a frozen version"
    assert hashlib.sha256(text.encode()).hexdigest() == GRADE_FROZEN[GRADE_VERSION]


from intent_scoring.pairwise_prompt import (
    PAIR_QUOTE_SYSTEM, PAIR_SYSTEM, PAIR_VERSION, build_pair_prompt, build_pair_quote_prompt,
    build_pair_repair_prompt,
)

PAIR_FROZEN = {"intent-pair-v2": "76a7637f6dd5986cf732c6a3b3357048bc1cd10c5789f6992f9f66ca49477b07"}


def test_pair_prompts_are_frozen():
    items = [{"id": "FIX-1", "type": "FIX", "expects": "change", "statement": "S"},
             {"id": "AMB-1", "type": "AMB", "expects": "compare", "statement": "Q",
              "options": ["a", "b"]}]
    text = (PAIR_SYSTEM + build_pair_prompt("<ISSUE>", items, "<A>", "<B>")
            + build_pair_repair_prompt("P", "R", ["E"]) + PAIR_QUOTE_SYSTEM
            + build_pair_quote_prompt("<A>", "<B>", [{"path": "FIX-1.A.intent_quote",
                                                      "source": "intent_a", "original": "o",
                                                      "reason": "r"}]))
    assert PAIR_VERSION in PAIR_FROZEN, f"{PAIR_VERSION} is not a frozen version"
    assert hashlib.sha256(text.encode()).hexdigest() == PAIR_FROZEN[PAIR_VERSION]
