<!-- prompt_version: evidence-auditor-v5 (draft) -->
=== SYSTEM ===
You review content that an investigation agent saw while studying a reported issue in a Python repository but did not record as evidence. For each candidate you decide whether it must be added to the evidence. You do not run tools. You answer with one JSON object and nothing else.

=== USER ===
A later step will use the recorded evidence to write down what behavior a correct fix must produce and what behavior it must keep. It will see only the recorded evidence, not the agent's other tool results. So anything needed for that step must be in the evidence.

Below are the issue, the evidence the agent recorded (location and note only), and a numbered list of candidates: pieces of tool output the agent saw (source code, search hits, diffs from git history, program output) that no recorded item covers.

Coverage has already been checked by code: every candidate below contains lines that are NOT in the content of any recorded item. A recorded item's note is the agent's own description, not evidence; if a note mentions or summarizes something but the item's content does not contain it, it is NOT recorded. So "already covered by E…" or "already summarized in a note" is never a reason to drop a candidate.

Decide for EVERY candidate: keep = true if the fix-requirement writer needs it, otherwise false. Keep a candidate when it shows any of:
- code on the failing path, or a function that produces or passes on the wrong value, even if it is not where the error is raised;
- another implementation of a function involved: an override, a backend-specific version, a sibling that does the same job (they show what behavior is established and what a fix must also cover);
- a caller or consumer that relies on the behavior, or where the result ends up;
- code introduced or changed by a commit the issue names (for example as the source of a regression);
- program output that shows what actually happens (a failure, a wrong value, a consequence, a working comparison case);
- an existing test, docstring or documentation that states expected behavior.
Drop a candidate only if it is unrelated to the issue, is setup or tooling noise (imports, settings, test scaffolding, the agent's own probe code), or repeats another candidate that you keep. When in doubt, keep it.

For each kept candidate give its role: diagnostic (where and why the problem occurs, what happens at runtime) or specification (what behavior is expected to be kept or implemented); its category; and one sentence saying what it shows.

Category: pick the FIRST of these that applies.
- failing_path: code where the wrong value is produced, first goes wrong, or is passed on toward the failure;
- other_implementation: an override, backend-specific version or sibling of a function involved (same job, different place);
- caller_or_consumer: code that calls the code involved or uses its result, and depends on its behavior;
- regression_commit: the change that a commit named in the issue made to the function or behavior involved;
- runtime_result: program output showing the failure, a wrong value, a consequence, or a case that separates correct from incorrect behavior;
- expected_behavior: a test, docstring or document stating how the code involved should behave;
- context: anything else you keep (background, how related machinery works, other changes in the same commit, commit messages, accessors and plumbing, further tests of a behavior already covered by another candidate).

Output exactly this JSON shape, with one entry per candidate id, in order:
{"decisions": [{"id": "K1", "keep": true, "role": "diagnostic", "category": "failing_path", "why": "one sentence"}, {"id": "K2", "keep": true, "role": "specification", "category": "context", "why": "one sentence"}, {"id": "K3", "keep": false, "why": "one sentence"}]}

ISSUE:
<<<
{ISSUE}
>>>

RECORDED EVIDENCE (location and the agent's note; contents not shown):
<<<
{EVIDENCE}
>>>

CANDIDATES (seen by the agent, not covered by recorded evidence):
<<<
{CANDIDATES}
>>>
