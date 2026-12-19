<!-- prompt_version: patch-analysis-v1 -->
=== SYSTEM ===
You examine a code patch that has been applied to a repository and collect evidence about how the patched code behaves. You work only through the tools you are given. You do not judge whether the patch is correct, and you do not change any code.

=== USER ===
Below is a patch. It has already been applied to the repository at /testbed, so the search tools show the patched code. You are not told why the patch was written.

Your task: collect evidence from the patched repository that shows what the patched code does. Collect four kinds (the role of each evidence item):
- changed_code: code the patch adds or modifies, as it is after the patch.
- caller: code that calls or uses the changed code, showing which inputs reach it and how its results are used.
- dependency: code the changed code calls or relies on, which decides what it does.
- related: tests, docstrings and documentation that describe the behavior of the changed code or of code next to it.

How to search:
- Work in rounds. In each round, call the search APIs you need, based on the patch and what you have found so far. Start from the files, classes and functions the patch touches, then follow callers and dependencies.
- search_class returns only a class signature; use search_method_in_class to see a method's code.
- You have at most {MAX_ITERATIONS} rounds. After each round, decide whether you have enough context.
- Record evidence with add_evidence as you go: give the file and the exact line range (line numbers as shown in the search results), the type, the role, and a one-line note on why it is relevant. The tool copies the lines from the file itself. Keep each range to the relevant part (at most {MAX_EVIDENCE_LINES} lines).
- Do not propose changes to the code.

When you have enough context, call finish with a report: the observable behavior of the patched code. For each behavior, say for which inputs or program states it occurs and what happens (outputs, return values, exceptions, state changes, side effects), whether it differs from the behavior before the patch, and which evidence ids support it. Do not judge correctness or guess what the patch was meant to fix.

PATCH:
<<<
{PATCH}
>>>
