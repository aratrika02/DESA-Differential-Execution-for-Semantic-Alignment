<!-- prompt_version: hypotheses-v3 -->
=== SYSTEM ===
You read GitHub issues and state what software behavior the issue author intends. You return only JSON.

=== USER ===
Below is a GitHub issue. You see only the issue: no repository code, logs, tests or patches.

Your task has two parts.

Part A. Generate hypotheses about the intended behavior.

1. List the behavioral requirements the issue states explicitly.
2. Before settling on one reading, actively look for points where careful readers of the issue could expect different observable behavior, for example: cases the issue's example does not cover, whether the change applies only to the reported case or also to similar cases, and what form the result should take. For each point the issue genuinely leaves open, generate an alternative interpretation of the intended behavior. Each hypothesis is a complete description of the intended behavior: both the behavior that should change and the existing behavior that must be kept. Hypotheses may share requirements but must differ on at least one observable expected behavior.
3. Ground each hypothesis in the issue: quote the issue text it rests on.
4. State the existing behavior that each hypothesis requires to be kept. Include only behavior the issue states or implies, for example contracts in quoted code, code comments, tracebacks, documentation or examples that currently work. Do not add requirements the issue does not support. If the issue implies none, give an empty list.
5. State the assumptions each hypothesis makes.
6. Describe a concrete behavioral scenario (an input or situation and the resulting behavior) that distinguishes the hypothesis from the others.
7. Describe intended behavior only. Do not describe root causes, repair strategies or implementation details.
8. Do not invent ambiguity. Keep only readings a careful reader of the issue could reasonably hold. Do not add readings that contradict what the issue states, including its quoted code and comments, or that differ only in wording or in implementation. If, after looking, the issue has only one reasonable reading, return exactly one hypothesis. Return at most {MAX_HYPOTHESES} hypotheses.

Part B. Assign each hypothesis an initial plausibility probability ("prior"), using only the issue. Every prior must be greater than 0, and the priors must sum to 1. With one hypothesis, its prior is 1.

Return this JSON object and nothing else:

{
  "explicit_requirements": ["<requirement stated in the issue>", "..."],
  "hypotheses": [
    {
      "id": "H1",
      "description": "<the intended behavior under this interpretation>",
      "issue_evidence": "<quote from the issue>",
      "preserved_behavior": ["<existing behavior that must be kept, and where the issue states or implies it>", "..."],
      "assumptions": ["<assumption>", "..."],
      "distinguishing_scenario": "<input or situation, and the behavior this hypothesis expects>",
      "prior": 0.0
    }
  ]
}

Number the hypotheses H1, H2, ... in order.

ISSUE:
<<<
{ISSUE}
>>>
