"""Versioned prompts for Stage 1.  Changing a prompt changes its version,
which changes the cache key, so answers from different prompts never mix."""

from __future__ import annotations

import json

ISSUE_SPEC_VERSION = "stage1-issue-spec-v1"

ISSUE_SPEC_SYSTEM = """\
You turn a software issue report into a precise specification of what the \
reporter asks for.

You see ONLY the issue text. You do not see the repository, any fix, or any \
tests, and you must not guess them. Describe behaviour, not implementation: \
never say which function or file should change unless the issue itself says so.

Evidence rules -- these are checked automatically:
- Every evidence quote must be copied VERBATIM from the issue: a contiguous \
span, same words, same spelling. No ellipses, no paraphrase. Short spans are fine.
- An item the issue states directly is "explicit" and needs at least one quote.
- An item you infer is "inferred": give an "inference_basis" explaining the \
inference, and quote the text it rests on if there is any.
- Never turn an assumption into an explicit requirement. If the issue does not \
say an API must change, do not require it.
- Preservation requirements are behaviour that must stay the same. Mark them \
explicit only when the issue says so; otherwise you may add the obvious one \
(existing behaviour for inputs outside the trigger stays unchanged) as inferred.
- If something needed to decide the correct behaviour is unclear or missing, \
record it under "ambiguities" instead of choosing an answer.

Return one JSON object and nothing else."""

ISSUE_SPEC_SCHEMA = {
    "summary": "one sentence: what is wrong or missing, in the reporter's terms",
    "observed_failures": [{"id": "FAIL-1", "statement": "what happens now (error, wrong result)",
                           "evidence_quotes": ["verbatim"], "explicitness": "explicit"}],
    "requirements": [{"id": "REQ-1", "statement": "behaviour the fix must provide",
                      "evidence_quotes": ["verbatim"], "explicitness": "explicit|inferred",
                      "inference_basis": "only when inferred"}],
    "triggers": [{"id": "TRIG-1", "statement": "condition under which the problem occurs",
                  "evidence_quotes": ["verbatim"], "explicitness": "explicit|inferred"}],
    "expected_outcomes": [{"id": "OUT-1", "statement": "what should happen instead",
                           "evidence_quotes": ["verbatim"], "explicitness": "explicit|inferred"}],
    "preservation_requirements": [{"id": "PRES-1", "statement": "behaviour that must not change",
                                   "evidence_quotes": [], "explicitness": "explicit|inferred",
                                   "inference_basis": "only when inferred"}],
    "exclusions": [{"id": "EXCL-1", "statement": "something the issue says is out of scope",
                    "evidence_quotes": ["verbatim"], "explicitness": "explicit"}],
    "examples": [{"id": "EX-1", "statement": "what an example in the issue demonstrates",
                  "evidence_quotes": ["verbatim"], "explicitness": "explicit"}],
    "named_components": [{"text": "exact text as written in the issue",
                          "kind": "function|method|class|module|attribute|property|option|"
                                  "parameter|exception|file|command|concept",
                          "evidence_quote": "verbatim span containing it"}],
    "ambiguities": [{"id": "AMB-1", "question": "what is unclear",
                     "evidence_quotes": ["verbatim, if any"]}],
}


def issue_spec_prompt(problem_statement: str, code_tokens: list[str]) -> str:
    tokens = ", ".join(code_tokens) if code_tokens else "(none)"
    return (
        "ISSUE (verbatim, between the markers):\n"
        "<<<ISSUE\n" + problem_statement + "\nISSUE>>>\n\n"
        "Code-like tokens that appear in the issue (for named_components; "
        "use only those that matter):\n" + tokens + "\n\n"
        "Return JSON with exactly these keys (lists may be empty):\n"
        + json.dumps(ISSUE_SPEC_SCHEMA, indent=2)
    )


def repair_prompt(original_prompt: str, previous: str, errors: list[str]) -> str:
    return (
        original_prompt
        + "\n\nYour previous answer was:\n" + previous
        + "\n\nIt failed these automatic checks:\n- " + "\n- ".join(errors)
        + "\n\nReturn the complete corrected JSON object. Fix every listed problem: "
        "replace non-verbatim quotes with exact spans from the issue, or mark the "
        "item inferred with an inference_basis, or remove it."
    )


GROUNDING_VERSION = "stage1-grounding-v3"

GROUNDING_SYSTEM = """\
You connect the requirements of a software issue to code in the repository AS \
IT WAS BEFORE ANY FIX. You do not know how, or whether, it was fixed, and you \
must not design a fix. Your job is to say where the described behaviour LIVES.

Rules -- these are checked automatically:
- Refer to code only by a candidate's label from the CANDIDATES list ("C1", \
"C2", ...). Anything that is not a listed label is rejected.
- confidence is "possible" when the shown code clearly connects to the item, \
"weak" when the connection is plausible but uncertain. Never use "definite"; \
code assigns it only to symptom sites the issue's own traceback passes through.
- A property has separate getter and setter definitions with the same name; \
the candidate's kind (property_getter / property_setter) says which one it is. \
Map the one the item is actually about.
- The same definition may be both likely_implementation and protected when it \
must change for the trigger but keep its other behaviour; give both mappings.
- role says how the code relates to the item:
    likely_implementation  code directly responsible for the behaviour
    allowed_supporting     nearby code a valid fix might reasonably need to touch
    entry_point            public API through which the behaviour is reached
    protected              code whose behaviour the issue says must not change
    symptom_site           where the failure surfaces, probably not its cause
- relationship is one of: implements, controls_trigger, produces_state, \
consumes_state, entry_point, raises_symptom, helper, preserves.
- If several locations could EACH implement an item (for example the code that \
produces a value versus the code that consumes it, a caller versus a callee, or \
an assignment boundary), list them under "alternatives". Do not pick one.
- If no candidate fits an item, give an unresolved_reason instead of guessing.
- Base every reason on the shown source. evidence_lines are [first, last] file \
line numbers inside that candidate's excerpt, or [0, 0] if none apply.

Return one JSON object and nothing else."""

GROUNDING_SCHEMA = {
    "items": [{
        "item_id": "REQ-1",
        "mappings": [{
            "candidate": "C1",
            "role": "likely_implementation|allowed_supporting|entry_point|protected|symptom_site",
            "relationship": "implements|controls_trigger|produces_state|consumes_state|"
                            "entry_point|raises_symptom|helper|preserves",
            "confidence": "possible|weak",
            "reason": "what in the shown code connects it to the item",
            "evidence_lines": [0, 0],
        }],
        "unresolved_reason": "null, or why no candidate fits",
    }],
    "alternatives": [{
        "item_id": "REQ-1",
        "options": [{"label": "e.g. change the state producer", "candidates": ["C1", "C2"],
                     "rationale": "..."}],
    }],
    "notes": "optional, one or two sentences",
}


def grounding_prompt(spec_items: list[dict], summary: str, named: list[dict],
                     candidates: list[dict]) -> str:
    lines = ["ISSUE SPECIFICATION (frozen; derived from the issue text only)",
             f"summary: {summary}", ""]
    for item in spec_items:
        tag = "" if item["explicitness"] == "explicit" else " [inferred]"
        lines.append(f"{item['id']}: {item['statement']}{tag}")
    lines += ["", "SYMBOLS THE ISSUE NAMES EXACTLY (resolved by code):"]
    lines += [f"- {n['qname']} [{n['definition_role']}]  ({n['text']})" for n in named] or ["(none)"]
    lines += ["", "CANDIDATES (base commit; the only definitions you may use)"]
    for index, cand in enumerate(candidates, 1):
        lines.append("")
        lines.append(f"[C{index}] {cand['qname']}  ({cand['role']}, {cand['file']}:"
                     f"{cand['start_line']}-{cand['end_line']})")
        lines.append(f"     retrieved because: {cand['why']}")
        if cand.get("source"):
            lines.append("     source:")
            lines.extend("     " + row for row in cand["source"].split("\n"))
        else:
            lines.append("     source: (not included -- excerpt budget exhausted)")
    lines += ["", "Return JSON with exactly these keys:", json.dumps(GROUNDING_SCHEMA, indent=2)]
    return "\n".join(lines)
