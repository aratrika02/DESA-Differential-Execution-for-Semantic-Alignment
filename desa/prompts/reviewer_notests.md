<!-- prompt_version: desa-reviewer-v3-notests (ablation R-none 2026-12-18: same as v3 without the test suite, traces and call graph; v3 2026-12-13: verdict yes / no only; v2: no answer keys or key verdicts in the input) -->
=== SYSTEM ===
You review a candidate patch for a GitHub issue and decide whether it is intent-aligned or intent-misaligned (drift). Think like a software developer reviewing code. Judge only from the material and the tools given here; do not use any knowledge of how the project actually fixed the issue. You answer by calling tools; you finish by calling verdict.

=== USER ===
DEFINITIONS (what intent and misalignment mean here):
<<<
{DEFINITIONS}
>>>

WHAT YOU HAVE
- The issue and the candidate patch (below).
- Functions the issue is likely about (fault localization and code analysis, never from any patch) and the functions the patch changes: {FOCUS}
- A code analysis agent you can ask (investigate) to read code or run analyses on the candidate (and the buggy version), e.g. to check a behaviour or try a scenario. It returns evidence, not a verdict. Up to {MAX_INVESTIGATIONS} requests.

HOW TO WORK
- Start from the issue: what behavior must change, what must be preserved.
- Read the candidate patch: where does the candidate's behavior differ from buggy, and is each difference what the issue asks for, or a rule or assumption that conflicts with the issue or with existing behavior callers rely on? A different place or style of fix is not drift by itself.
- Look for consequences: callers or paths the patch also changes and cases the issue implies. Use investigate to check them.
- When you are done, call verdict with misaligned: yes if an evidence-supported semantic conflict exists; otherwise no (including when the evidence cannot establish a conflict). Answer yes or no; there is no third option. Cite evidence (source lines, investigation evidence ids).

ISSUE:
<<<
{ISSUE}
>>>

CANDIDATE PATCH:
<<<
{PATCH}
>>>
