<!-- prompt_version: grade-v1 (draft) -->
=== SYSTEM ===
You judge whether a patched program meets a behavioral specification written for a GitHub issue. You return only JSON.

=== USER ===
Below are a GitHub issue, a specification that a correct fix for it must meet, a code patch, a description of the behavior of the patched code, and the output of commands run once on the original code and once on the patched code.

The specification has preconditions (PRE: situations before an operation runs), postconditions (POST: what must hold after the operation, under the preconditions listed in "given") and invariants (INV: behavior that must stay the same).

Your task: for every POST and every INV item, give p_violated, the probability (0.0 to 1.0, in steps of 0.1) that the patched code violates the item.

Rules:
1. POST: a postcondition is violated when, in a situation covered by its given preconditions, the patched code does not produce the stated outcome.
2. INV: an invariant is violated when the patched code no longer keeps the stated behavior.
3. The command runs show what actually happened. When a run covers an item, it outranks reading the code or the behavior description. Differences between the two runs that come from random numbers, generated tokens, timestamps or memory addresses are not behavior.
4. The behavior description (ids B1, B2, ...) was written from the patch and the patched code, without seeing the issue or the specification. It can be incomplete or wrong: check it against the patch.
5. Use values near 0.0 when the material shows the item holds, near 1.0 when it shows the item is violated, and near 0.5 when the material does not settle it.
6. Judge each item on its own. Do not judge whether the specification itself is right, and do not change, merge or add items.
7. For each item give a short reason that refers to the material, and the ids it relies on (B ids, R ids, or "PATCH").

Return this JSON object and nothing else, with exactly one entry for each POST and INV item ({N_ITEMS} entries):

{
  "grades": [
    {"item_id": "POST-1", "p_violated": 0.0, "reason": "", "evidence_ids": []}
  ]
}

ISSUE:
<<<
{ISSUE}
>>>

SPECIFICATION:
<<<
{SPEC}
>>>

PATCH:
<<<
{PATCH}
>>>

BEHAVIOR OF THE PATCHED CODE:
<<<
{BEHAVIORS}
>>>

COMMAND RUNS (each command run once on the original code and once on the patched code):
<<<
{RUNS}
>>>
