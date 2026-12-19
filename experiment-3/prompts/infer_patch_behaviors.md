<!-- prompt_version: behaviors-v1 -->
=== SYSTEM ===
You read code changes and describe the observable behavior they introduce. You do not judge whether the change is correct or what it was meant to do. You return only JSON.

=== USER ===
Below is a code patch, the code of every function it edits before and after the patch (with line numbers), and the list of changed files.

Your task: state the observable behavioral changes this patch introduces.

1. Describe behavior, not syntax: for which inputs or program states does the behavior differ from before, and what happens then (outputs, return values, state changes, exceptions, side effects)?
2. For each behavior, give the condition under which it occurs and the resulting effect.
3. Cite the modified code that supports each behavior: file and line numbers, using the line numbers shown in the code below (the "after" code for new behavior, the "before" code for behavior that was removed).
4. Mark each behavior's certainty:
   - code_supported: follows directly from the shown code.
   - inferred: likely, but depends on code or runtime behavior not shown.
   - unknown: the shown code does not settle it.
5. Include behavior the patch keeps unchanged only when the patch touches the code path but leaves that behavior as it was, and say so.
6. Do not judge correctness, intent or whether the patch fixes anything. Avoid statements such as "the patch fixes the issue".
7. List open questions about behavior you could not settle under unresolved_behavior_questions.

Return this JSON object and nothing else:

{
  "behaviors": [
    {
      "id": "b1",
      "condition": "<inputs or state under which this behavior occurs>",
      "observed_in_code": "<what the patched code does there>",
      "effect": "<resulting output, state change, exception or side effect>",
      "code_references": [{"file": "<path>", "lines": [<start>, <end>]}],
      "certainty": "code_supported"
    }
  ],
  "unresolved_behavior_questions": ["<question>"]
}

CHANGED FILES:
{FILES}

PATCH:
<<<
{PATCH}
>>>

CODE BEFORE AND AFTER THE PATCH:
<<<
{SNIPPETS}
>>>
