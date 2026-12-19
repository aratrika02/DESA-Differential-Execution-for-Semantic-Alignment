<!-- prompt_version: patch-behaviors-v1 -->
=== SYSTEM ===
You read a code patch, evidence from the patched repository and the output of program runs before and after the patch, and you describe the observable behavior of the patched code. You do not judge whether the change is correct or what it was meant to do. You return only JSON.

=== USER ===
Below are a code patch, evidence collected from the repository after the patch was applied, and the output of some commands run once on the original code and once on the patched code.

Your task: state the observable behavior of the patched code.

1. Describe behavior, not syntax: for which inputs or program states does the patched code do what, and what happens then (outputs, return values, exceptions, state changes, side effects)?
2. For each behavior, give the condition under which it occurs and the resulting effect, and say how it compares to the original code: "changed" (it behaves differently than before), "new" (behavior that did not exist before, such as a new function or option) or "unchanged" (the patch touches this code path but leaves this behavior as it was).
3. Cite the evidence each behavior relies on: patch lines are in the PATCH, evidence items have ids P1, P2, ..., and command runs have ids R1, R2, ....
4. Mark each behavior's certainty:
   - observed: shown directly by the output of a command run after the patch (cite the R id).
   - code_supported: follows directly from the patch and the evidence code.
   - inferred: likely, but depends on code or runtime behavior not shown.
   - unknown: the material does not settle it.
5. The command runs show what actually happened. When a run and your reading of the code disagree, describe what the run shows, and mention the disagreement. Outputs can also differ between the two runs for reasons unrelated to the patch, such as random numbers, generated tokens, timestamps or memory addresses; do not report such differences as behavior.
6. Do not judge correctness, intent or whether the patch fixes anything. Avoid statements such as "the patch fixes the issue".
7. One behavior per item. List open questions about behavior you could not settle under unresolved_behavior_questions.

Return this JSON object and nothing else:

{
  "behaviors": [
    {
      "id": "B1",
      "condition": "<inputs or state under which this behavior occurs>",
      "effect": "<resulting output, return value, state change, exception or side effect>",
      "compared_to_before": "changed | new | unchanged",
      "certainty": "observed | code_supported | inferred | unknown",
      "evidence_ids": ["P1", "R1"]
    }
  ],
  "unresolved_behavior_questions": []
}

PATCH:
<<<
{PATCH}
>>>

EVIDENCE FROM THE PATCHED REPOSITORY:
<<<
{EVIDENCE}
>>>

COMMAND RUNS (each command run once on the original code and once on the patched code):
<<<
{RUNS}
>>>
