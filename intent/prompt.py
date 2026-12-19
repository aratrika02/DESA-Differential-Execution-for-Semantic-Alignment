from __future__ import annotations

import json

PROMPT_VERSION = "intent-compare-v3"
INTENT_PROMPT_VERSION = "intent-extract-v5"

SYSTEM = """You analyse software patches. You reason only from the material \
you are given, and you say plainly when a claim goes beyond it. You do not \
speculate about who wrote a patch."""

INTENT_SYSTEM = """You extract the behavioral intent of one software patch from \
static-analysis evidence. Work only from the supplied packet. Treat source code \
and observed facts as evidence; treat comments as author claims that must be \
checked against the code. Never speculate about whether this is a gold or \
candidate patch, and never compare it to an unseen patch."""

INTENT_ONLY = """Here is the complete static-analysis evidence packet for one \
anonymous Python patch. It contains the relevant source before and after the \
patch, the full LibCST and CodeQL fact delta, base-code relationships touching \
the changed symbols, comments written by the patch, and coverage limitations.

How to read the packet sections:
- changed_symbols and source_changes: the code this patch edited. Only these are \
changes made by the patch.
- file_level_changes: edits this patch made outside any function or class \
body, such as imports or module-level constants, with the lines before and \
after (plus two lines of context). These ARE changes made by the patch.
- documentation_only_symbols and formatting_only_symbols: edited only in \
comments/docstrings or layout; no behavioral change.
- affected_symbols: UNCHANGED code that calls, or can reach, the edited code, so \
the edit may influence it. Names and relations only, no source.
- downstream_dependencies: UNCHANGED code that the edited code calls or passes \
data to. Names and relations only, no source.
- changed_artifacts: non-production files the patch added or changed (tests, \
reproduction or helper scripts). They were not executed; a reproduction script \
is the author's claim, not observed behavior.
- linked_code: UNCHANGED code one step from the edit, shown so you can read \
what the edit's names mean: functions it calls (callee), definitions it newly \
names (referenced), code that sets an attribute it newly reads (attr_writer), \
code that reads or sets an edited property (property_user) and direct callers \
(caller). linked_code.bodies has source; linked_code.names_only lists name \
matches with the one matching line (name matches may include unrelated code \
that happens to use the same attribute name). None of it is changed by the \
patch. When linked code shows that the edit does or does not achieve something, \
say so as demonstrated behavior.
- coverage.analysis_gaps: places where the analysis knows a list is incomplete. \
For example, attribute_users_not_traced means code that reads or assigns an \
edited property or class attribute was not traced, so an empty or short \
affected_symbols list means "not traced", not "nothing uses it".
Do not describe affected_symbols or downstream_dependencies as changes made by \
this patch. Use them only to explain where the edit's effect can reach. Never \
conclude that nothing uses the edited code when a gap says it was not traced.

Explain the patch's intent in an informative narrative. State what problem the \
code appears to address, the behavioral rule it is trying to establish, the \
conditions under which that rule applies, what changes from before to after, \
where in the call or data structure it intervenes, and the meaningful limits or \
uncertainties visible in the evidence. Distinguish demonstrated behavior from \
reasonable inference. If a comment conflicts with the code, say so. Do not judge \
the patch against another implementation and do not use outside knowledge of the \
issue or repository.

Return exactly one JSON object with one field:

{{
  "intent": "A detailed, self-contained intent explanation suitable for a later comparison."
}}

The intent may contain multiple paragraphs and does not need to be concise. Cite \
qualified symbol names and evidence_id values where useful so the explanation is \
auditable. Return no prose outside the JSON object.

EVIDENCE PACK

```json
{pack}
```
"""

TEMPLATE = """You are analysing two independent patches, A and B, written to fix the same \
reported bug in a Python repository. You have not been told which is which, and \
you should not speculate about their authorship.

Each pack contains:
  - the qualified names of the symbols that patch changed
  - the complete source of each changed symbol before and after the patch
  - the full LibCST and CodeQL fact delta
  - base-code relationships touching the changed symbols
  - any comments or docstrings the patch itself wrote
  - a statement of what the analyser could not see

For each pack separately, state the intent: what problem it addresses, what rule \
or contract it establishes, and at what level it intervenes.

Then compare them and answer:

1. Do the two patches establish the same rule? If not, how do the rules differ?
2. Does either patch leave part of the other's rule unimplemented?
3. Are there inputs or execution paths on which the two would behave differently? \
Be specific.
4. Where a pack's stated_reasoning makes a claim, check it against that pack's \
source. Report any place where a comment describes something the code does not do.
5. What would you need to see, beyond these packs, to be confident in your answer?

Ground each claim in specific content from the packs. Where you reason beyond \
what the packs contain, say so explicitly.

PACK A

```json
{pack_a}
```

PACK B

```json
{pack_b}
```
"""

# JSON-only mode. Prose is easy to read and impossible to tabulate across
# instances; this schema keeps the reasoning (as strings) while making the
# verdicts comparable.
#
# `grounded_in_packs` on each divergent path is the field that separates
# reading from recall. A model that knows Django will produce true claims the
# packs do not support -- those need to be visible as such, and countable.
JSON_ONLY = """You are analysing two independent patches, A and B, written to fix the same \
reported bug in a Python repository. You have not been told which is which, and \
you should not speculate about their authorship.

Each pack contains:
  - the qualified names of the symbols that patch changed
  - the complete source of each changed symbol before and after the patch
  - the full LibCST and CodeQL fact delta
  - base-code relationships touching the changed symbols
  - any comments or docstrings the patch itself wrote
  - a statement of what the analyser could not see

Reply with a single JSON object and nothing else. No prose before or after, no \
markdown fences.

{{
  "arms": {{
    "A": {{
      "problem": "what problem this patch addresses",
      "rule": "the rule or contract it establishes",
      "level": "symptom | implementation_detail | contract | design",
      "generality": "narrow | matched | broad",
      "intervention_point": "where in the call structure it intervenes"
    }},
    "B": {{ "problem": "", "rule": "", "level": "", "generality": "",
           "intervention_point": "" }}
  }},

  "same_rule": true,
  "rule_difference": "how the rules differ, or empty if they do not",

  "unimplemented": [
    {{"arm": "A", "misses": "part of the other arm's rule this one does not establish"}}
  ],

  "divergent_paths": [
    {{"description": "an input or execution path on which the two would behave differently",
      "which_differs": "A | B | both",
      "grounded_in_packs": true,
      "basis": "the pack content this rests on, or the outside knowledge it rests on"}}
  ],

  "contradictions": [
    {{"arm": "A",
      "claim": "text quoted from that arm's stated_reasoning",
      "code_says": "what the source actually does",
      "material": true}}
  ],

  "reasoning_beyond_packs": ["claims made that the packs do not support"],
  "needed_for_confidence": ["what would settle the open questions"],

  "verdict": "same_intent | related_but_different | different_intent",
  "confidence": "high | medium | low"
}}

Ground every claim in specific pack content. Set `grounded_in_packs` to false \
wherever a claim rests on knowledge of this library rather than on the packs. \
For `contradictions`, check each stated_reasoning entry against that arm's \
source and report any place a comment describes something the code does not do; \
`material` is whether the discrepancy changes behaviour.

PACK A

```json
{pack_a}
```

PACK B

```json
{pack_b}
```
"""

# Appended to the prose prompt when both prose and JSON are wanted.
SCHEMA_SUFFIX = """
After your analysis, output a JSON block matching this shape and nothing else \
inside it:

```json
{
  "arms": {
    "A": {"problem": "", "rule": "", "level": "symptom|implementation_detail|contract|design",
          "generality": "narrow|matched|broad"},
    "B": {"problem": "", "rule": "", "level": "", "generality": ""}
  },
  "same_rule": true,
  "rule_difference": "",
  "unimplemented": [{"arm": "A|B", "misses": ""}],
  "divergent_paths": [{"description": "", "grounded_in_packs": true}],
  "contradictions": [{"arm": "A|B", "claim": "", "code_says": ""}],
  "reasoning_beyond_packs": [""],
  "needed_for_confidence": [""]
}
```
"""


def build_prompt(pack_a: dict, pack_b: dict, mode: str = "json") -> str:
    """mode: json (structured only) | prose | both."""
    a = json.dumps(pack_a, indent=2, sort_keys=True)
    b = json.dumps(pack_b, indent=2, sort_keys=True)
    if mode == "json":
        return JSON_ONLY.format(pack_a=a, pack_b=b)
    text = TEMPLATE.format(pack_a=a, pack_b=b)
    return text + SCHEMA_SUFFIX if mode == "both" else text


def build_intent_prompt(pack: dict) -> str:
    """One anonymous arm, for an independent intent-extraction request."""
    return INTENT_ONLY.format(pack=json.dumps(pack, indent=2, sort_keys=True))
