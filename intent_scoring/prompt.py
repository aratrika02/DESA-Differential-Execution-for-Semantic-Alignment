"""Versioned prompts for intent scoring.

Changing a prompt means bumping its version: the version is part of the cache
key, so answers from different prompts never mix.
"""

from __future__ import annotations

import json

SPEC_VERSION = "intent-spec-v6"
MAX_ITEMS = 12

SPEC_SYSTEM = """You write the answer key for a software issue: a checklist of \
what a correct fix must achieve, using ONLY the issue text.

You do not see the repository, any patch, any tests or any discussion of a \
fix, and you must not guess them. The checklist will later be used to grade \
descriptions of different patches, so it must be fair to every reasonable fix.

Return one JSON object and nothing else."""

SPEC_SCHEMA = {
    "items": [
        {
            "id": "FIX-1",
            "type": "FIX | RULE | STATE | PRES | AMB",
            "statement": "one plain sentence: one behavior that must be true after the fix "
                         "(for AMB: the open question)",
            "issue_quote": "one contiguous excerpt copied verbatim from the issue",
            "basis": "explicit | inferred",
            "state_kind": "STATE only: new | existing",
            "options": ["AMB only: 2-4 concrete ways the question could be resolved"],
        }
    ],
    "option_states": [
        {
            "state": "one setting of the option the issue touches, e.g. 'option absent'",
            "default": "true only for the absent / default / OFF setting, else false",
            "covered_by": "the id of the ONE item that says how this setting behaves",
        }
    ],
}

SPEC_TEMPLATE = """Write the intent checklist for the issue below.

ITEM TYPES
- FIX: the reported failure must stop. Write the observable outcome (for \
example "loading an empty config file returns an empty mapping instead of \
raising KeyError"). Every issue that reports a failure needs at least one FIX item.
- RULE: a new or changed behavior the issue asks for, beyond simply stopping \
the failure.
- STATE: only when the issue touches an option, flag, parameter or API that has \
several states. One item per state that matters: absent/default/OFF, ordinary \
ON, and any new value the issue introduces. Unless the issue asks for a \
breaking change, the states that worked before must keep their old behavior. \
Set state_kind to "new" when the fix must make this state behave differently \
from before (including a state that currently fails), and "existing" when the \
state already worked and must keep behaving as before. Do not write a STATE \
item for a state that a FIX or RULE item already covers; STATE items are for \
the option's other states.
- PRES: a SPECIFIC behavior next to the change that must keep working, \
concrete enough that a description of a patch could confirm or contradict it \
(for example "when caching is turned off, every call recomputes the result"). Never \
write generic items such as "existing functionality keeps working" or "tests \
still pass". A state of an option belongs in STATE only, never also in PRES.
- AMB: an OBSERVABLE behavior the issue leaves open, where correct fixes could \
reasonably produce different results (for example which value is returned in a \
case the issue does not cover). Give 2-4 concrete options, each an observable \
result. Never ask where, how, or at which point in the code to fix: that is not \
an ambiguity about behavior. Do not invent ambiguity: if the issue settles the \
question, write a FIX/RULE/STATE item instead. A behavior an AMB item leaves \
open must not appear as a requirement in any other item.

OPTION SETTINGS
If the issue touches an option, flag, parameter or API that has several \
settings, list every setting in "option_states" before writing the STATE \
items: the absent/default/OFF setting (mark it "default": true), the ordinary \
ON setting, and each new value the issue introduces. For each setting give \
the id of the ONE item that says how it behaves: a STATE item, or the FIX/RULE \
item when that item already covers it. Code checks this list: every setting \
needs exactly one item, no item may cover two settings, every STATE item must \
be the item for exactly one setting, and the default setting must be listed. \
If the issue touches no such option, return "option_states": [] and no STATE \
items.

RULES
1. Describe behavior, not where or how to fix it. Do not require a particular \
function, file or code location to change. When the issue names a cause (for \
example "a helper receives bytes where text is expected"), write the FIX item about the \
outcome that must follow, so that a fix removing the cause at a different \
point in the code can still satisfy it. Do not add an item that only restates \
the cause or requires it to be removed in a particular way.
2. One behavior per item, and each behavior in only one item. If a sentence \
needs "and", split it. Do not add an item that restates another item for the \
issue's own example. When the issue gives an example of a general rule, write \
ONE item for the rule and mention the example inside it; do not give the \
example and the rule separate items, even under different types.
3. issue_quote must be ONE contiguous excerpt copied verbatim from the issue: \
same words, same spelling, no ellipses, no paraphrase. Short excerpts are \
fine. For an inferred item, quote the text it follows from.
4. basis is "explicit" when the reporter asks for it, "inferred" when it \
follows from what the issue says. Code quoted in the issue (tracebacks, source \
lines, code comments) shows the OLD behavior, not a request: an item drawn from \
it is "inferred". Never present an assumption as explicit.
5. At least one FIX or RULE item. At most {max_items} items in total; prefer \
fewer, sharper items.
6. Before returning, check every pair of items: no two items may describe the \
same behavior, and no item may require something an AMB item leaves open. \
Merge or remove items that fail this check.
7. ids are the type followed by a number: FIX-1, FIX-2, RULE-1, STATE-1, \
PRES-1, AMB-1. Leave "options" out of every item that is not AMB, and "state_kind" out of \
every item that is not STATE.

Return JSON with exactly this shape:
{schema}

ISSUE (verbatim, between the markers):
<<<ISSUE
{issue}
ISSUE>>>
"""


def build_spec_prompt(problem_statement: str) -> str:
    return SPEC_TEMPLATE.format(
        max_items=MAX_ITEMS,
        schema=json.dumps(SPEC_SCHEMA, indent=2),
        issue=problem_statement,
    )


def build_spec_repair_prompt(original_prompt: str, previous: str, errors: list[str]) -> str:
    return (
        original_prompt
        + "\n\nYour previous answer was:\n" + previous
        + "\n\nIt failed these automatic checks:\n- " + "\n- ".join(errors)
        + "\n\nReturn the complete corrected JSON object. Fix every listed problem: "
        "replace a non-verbatim issue_quote with an exact excerpt from the issue, "
        "or remove the item if the issue cannot support it. Keep items that "
        "passed unchanged."
    )
