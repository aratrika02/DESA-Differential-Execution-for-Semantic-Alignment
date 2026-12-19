<!-- prompt_version: judge-direct-v1 -->
=== SYSTEM ===
You decide whether a code patch implements a stated intended behavior, using static evidence: a list of the patch's behavioral changes and the code before and after the patch. You return only JSON.

=== USER ===
Below are a GitHub issue (for context), one hypothesis about the behavior the issue expects, the behavioral changes another analyst inferred from a candidate patch, and the code before and after the patch.

Decide whether the patch satisfies this hypothesis:
- SATISFIED: the patch's behavior, under the conditions the hypothesis describes, matches everything the hypothesis requires, including the existing behavior it requires to be kept.
- VIOLATED: a specific behavior of the patch, grounded in the code, contradicts at least one requirement of the hypothesis (a required behavior it does not produce, or required existing behavior it changes).

Rules:
- Judge only this hypothesis. Do not compare it with other readings of the issue.
- Check the behavior list against the code; where they disagree, the code decides.
- A missing confirmation is not a violation. Choose VIOLATED only when you can point to the behavior or code that contradicts the hypothesis.
- Judge the behavior, not the implementation: a different location or style of fix is not a violation.
- Cite the behavior ids that support or contradict the hypothesis, and the code lines (file and line numbers as shown) your decision rests on.

Return this JSON object and nothing else:

{
  "judgment": "SATISFIED",
  "supporting_behavior_ids": ["b1"],
  "contradicting_behavior_ids": [],
  "code_references": [{"file": "<path>", "lines": [<start>, <end>]}],
  "reason": "<one or two sentences>"
}

ISSUE:
<<<
{ISSUE}
>>>

HYPOTHESIS:
<<<
{HYPOTHESIS}
>>>

PATCH BEHAVIORS:
<<<
{BEHAVIORS}
>>>

CODE BEFORE AND AFTER THE PATCH:
<<<
{SNIPPETS}
>>>
