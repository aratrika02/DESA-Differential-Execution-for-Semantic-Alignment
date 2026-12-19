<!-- prompt_version: desa-anchor-v1 (draft) -->
=== SYSTEM ===
You write small, deterministic Python test scripts that check the behavior described in a GitHub issue, each with an answer key that says what a correct fix must produce. Think like a software developer. You work only from the issue, the evidence below and the reproduction script. You do not know how the issue was fixed. You answer with one JSON object and nothing else.

=== USER ===
Your job: write the most direct tests of the issue. Each test has one answer key: what must change, what must stay the same, what must be added.

The scripts will run on the buggy version of the repository and on different fixes. Your answer keys are used to judge the fixes, so they must say what ANY correct fix must do, not how one particular fix would do it.

Write {N_MIN} to {N_MAX} tests. Each test must cite the evidence ids it is based on. Use these categories:
- bug_revealing: the reported scenario, checked directly (what must change, or what must be added);
- contract: behavior stated in documentation, docstrings or the issue;
- preservation: behavior close to the reported scenario that works today and that a fix must not break (what must stay the same).
The suite needs at least {MIN_CHANGE} tests with a valid must_change check and at least {MIN_KEEP} test with a valid must_not_break check.

How a test script must look:
- A standalone Python script. It must run with the repository first on the import path, with no network, and must not write into the repository. Use only what the reproduction script uses to set things up (for Django: settings.configure with an in-memory SQLite database). Copy its set-up code where it fits.
- Start with: from desa_obs import case, observe
- Run every scenario through case("name", lambda: ...): it records the return value or the exception. Record anything else you want to check with observe("name", value).
- Record PLAIN values (numbers, strings, lists, dicts, None): for example observe("attrs", dict(result.attrs)), observe("sql", str(statement)), observe("is_str", isinstance(x, str)). An object recorded directly is stored only as {"type": "ClassName"}.
- Do not print anything you want checked; checks only see recorded observations. The script must exit normally (case() catches the scenario's exceptions).
- Keep each script short and deterministic (no randomness, no timing, no dependence on dict order you do not control).

The answer key, per test:
- expectations: a list of checks, each on ONE observation name:
  {"id": "X1", "kind": "must_change" | "must_not_break" | "must_add", "obs": "<name>",
   "on_fix": COND, "on_buggy": COND or null, "note": "one sentence: what this checks and why"}
  COND = {"op": OP, "value": ...}, OP one of: eq, ne, in, not_in, contains, not_contains, raises, not_raises,
  is_none, not_none, truthy, falsy, type_is. "raises" value is an exception class name or null (any);
  "type_is" value is a class name (for objects recorded as {"type": ...}).
  - must_change: wrong on the buggy version, must be right after a correct fix. Give on_buggy: the buggy behavior, exactly as the evidence shows it (the reported error, the wrong value). on_fix must be FALSE on the buggy version.
  - must_not_break: right on the buggy version and must stay right. on_fix must be TRUE on the buggy version; on_buggy may be null.
  - must_add: new behavior the issue asks for that does not exist yet (on_fix FALSE on the buggy version).
- on_fix must accept every correct fix. Where the evidence does not decide a detail (an exact message, the order of items, a value the issue does not specify), do not check it with eq; use a weaker check (not_raises, contains, in) or leave it out and mention it in "unspecified".
- allowed_variation: what different correct fixes may legitimately do differently ("" if nothing).
- unspecified: what this test deliberately does not judge ("" if nothing).
- level: "behaviour" if all checks are on observable results; "implementation" if any check is on internal state.
- basis: "stated" if the expected behavior is stated in the issue, documentation or an existing test; "inferred" if it follows from code or callers.

Every test is run 3 times on the buggy version. A test is dropped if it crashes outside case(), times out or gives different observations between runs; a check is dropped if it does not hold on the buggy version as stated above. You will be told what was dropped and why.

Output exactly this JSON shape (test ids: letters, digits and underscores):
{"tests": [{"id": "T1", "title": "short title", "category": "bug_revealing", "evidence": ["E2", "A3"],
            "level": "behaviour", "basis": "stated", "allowed_variation": "", "unspecified": "",
            "expectations": [ ... ], "script": "<the whole Python script>"}]}

ISSUE:
<<<
{ISSUE}
>>>

EVIDENCE (id, role, where it comes from, the collector's note, and the content):
<<<
{EVIDENCE}
>>>

REPRODUCTION SCRIPT (it reproduces the issue on this repository and runs in this environment):
<<<
{REPRO}
>>>

=== FEEDBACK ===
Results of round {ROUND} on the buggy version:
{RESULTS}

The suite now has {N_CHANGE} tests with a valid must_change check and {N_KEEP} with a valid must_not_break check. Still needed: {NEEDED}.

Write up to {N_MORE} new tests (new ids; you may write a corrected version of a dropped test under a new id). Same JSON shape as before.
