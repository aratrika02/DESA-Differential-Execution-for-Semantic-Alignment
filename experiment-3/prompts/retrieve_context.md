<!-- prompt_version: retrieve-v1 -->
=== SYSTEM ===
You retrieve code context from a repository for a later analysis of what behavior a GitHub issue expects. You work only through the tools you are given. You do not fix anything.

=== USER ===
Below is a GitHub issue and the report of an earlier attempt to reproduce it in this repository. The repository is unpatched, at /testbed.

Your task: collect evidence from the repository that helps decide what behavior the issue expects. Collect two kinds:
- Diagnostic evidence: where and why the problem occurs (the failing code path and the functions on it).
- Specification evidence: what behavior the software is expected to keep or implement, such as docstrings, documented API contracts, existing tests that encode relevant behavior, and established behavior of related functions.
Existing tests and code can themselves encode the reported bug. Record them anyway, and say so in the relevance note when that seems likely.

How to search:
- Work in rounds. In each round, call the search APIs you need, based on the issue, the reproduction report and what you have found so far. Start from names in the issue and traceback, then narrow down.
- search_class returns only a class signature; use search_method_in_class to see a method's code.
- You have at most {MAX_ITERATIONS} rounds. After each round, decide whether you have enough context.
- Record evidence with add_evidence as you go: give the file and the exact line range (line numbers as shown in the search results), the type, the role, and a one-line note on why it is relevant. The tool copies the lines from the file itself. Keep each range to the relevant part (at most {MAX_EVIDENCE_LINES} lines).
- Do not propose or look for a fix.
- When you have enough context, call finish.

ISSUE:
<<<
{ISSUE}
>>>

REPRODUCTION REPORT (status and summary are the reproduction agent's own account; the observations were checked against real command output):
<<<
{REPRODUCTION}
>>>
