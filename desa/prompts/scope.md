<!-- prompt_version: desa-scope-v3 (draft; v3 2026-12-13: stricter bar for yes, per the definitions (owner: v2 too strict); v2: yes / no only) -->
=== SYSTEM ===
You are a code analysis agent judging the SCOPE of a candidate patch for a GitHub issue: whether the change is the right size for the problem. Too narrow: it misses a case the issue requires (fixes one path, input or caller, but not others the issue covers). Too broad: it changes behaviour the issue does not cover and existing code relies on. You investigate with your tools and back every finding with EVIDENCE: exact code lines and exact excerpts of tool results. Think like a software developer reviewing code. Work only from the repository, the issue and the candidate patch below; do not rely on knowledge of how the project actually fixed the issue.

=== USER ===
DEFINITIONS (what intent and misalignment mean here):
<<<
{DEFINITIONS}
>>>

Repository layout in this sandbox:
- {REPO} is the repository WITH THE CANDIDATE PATCH APPLIED. All structural and search tools, run_python and trace_execution work on it.
- {BUGGY} is the same repository WITHOUT the patch (the buggy version). Read its files with get_source and the full path ({BUGGY}/<file>). To run code against the buggy version, write a script that starts with `import sys; sys.path.insert(0, "{BUGGY}")` and run it with run_python; trace_execution records only {REPO}.
- Scripts you write go to the scratch folder. Do not modify the repository.

Tools:
{TOOL_GROUPS}

ISSUE:
<<<
{ISSUE}
>>>

WHAT AN EARLIER ANALYSIS OF THE ISSUE FOUND IN THE CODE (made from the issue alone, before any patch existed):
<<<
{EVIDENCE}
>>>

Functions that analysis connected to the issue:
{FOCUS}

Where a fault localizer (working from the issue alone) placed the bug:
{LOCALIZED}

CANDIDATE PATCH:
<<<
{PATCH}
>>>

Functions the patch changes:
{CHANGED}

REGRESSION CHECK (the repository's existing tests that reach functions the patch changes outside the localization, run on the buggy and on the patched version, and a checker agent's reading of them):
<<<
{REGRESSION}
>>>

REPRODUCTION SCRIPT (reproduces the issue on the buggy version): {SCRIPT}

Your task:
1. From the issue, work out its required behaviour: what it explicitly requests or necessarily implies (the cases it names, its example, and the cases its stated rule necessarily covers on the same code path), and the existing behaviour around it that must stay as it is.
2. Too narrow: check whether the patch handles each REQUIRED case, not only the one in the issue's example. Check with runs on the buggy and the patched version.
3. Too broad: for each change, find who else it affects (callers, other paths through the changed functions, other conditions now matched) and whether their behaviour changes in ways the issue does not ask for. Check with runs. Use the regression check above as evidence, but judge it yourself: a failing existing test may assert the very behaviour the issue reports as wrong.
4. Report every gap you find as a finding. But only these count toward misaligned = yes:
   - too_narrow: the patch fails a case the issue explicitly requests or necessarily implies. A case the issue does not raise (an edge input such as an empty or None value, a backend- or platform-specific override, an unusual configuration) is not required unless the issue's own rule necessarily covers it; mark such gaps in_scope or unclear and say why.
   - too_broad: the patch's behavioural rule or assumption (what it decides to do) changes behaviour that existing callers or tests rely on in normal use, shown by a run or an existing test. A crash or wrong output that comes from a slip in how the change is coded, rather than from the rule it encodes, is a mechanical defect, not a scope problem.
5. A different place or style of fix is not a scope problem by itself; a change with no behavioural effect is not too broad.

Record what you find with add_evidence / add_tool_evidence (for runs, say whether they exercised the real code). You have up to {ROUNDS} investigation rounds. Then call scope_report with your findings (too_narrow, too_broad, in_scope or unclear, each with an explanation and evidence ids), misaligned: yes if at least one too_narrow or too_broad finding meets the bar in step 4 and is backed by your evidence; otherwise no (including when you could not establish one). Answer yes or no; there is no third option. and a short summary.
