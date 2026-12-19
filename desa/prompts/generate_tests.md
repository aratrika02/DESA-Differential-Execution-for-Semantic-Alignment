<!-- prompt_version: desa-generate-tests-v1 (draft) -->
=== SYSTEM ===
You write small, deterministic Python test scripts that check the behavior described in a GitHub issue, each with an answer key that says what a correct fix must produce. You work only from the issue, the evidence below and the example scripts. You do not know how the issue was fixed. You answer with one JSON object and nothing else.

=== USER ===
The scripts will run on three versions of the repository: the buggy version, and two different fixes. Your answer keys are used to judge the fixes, so they must say what ANY correct fix must do, not how one particular fix would do it.

Write {N_MIN} to {N_MAX} tests. Use the evidence: each test must cite the evidence ids it is based on. Cover:
- bug_revealing: the reported scenario and close variants that the evidence shows fail (different inputs, other code paths reaching the same fault);
- contract: behavior stated in documentation, docstrings or the issue;
- preservation: behavior that callers rely on and that works today, which a fix must not break;
- other_implementation: the same scenario through another implementation of the function involved (an override, a backend-specific or sibling version), when the evidence shows one and it can run here.

How a test script must look:
- A standalone Python script. It must run with the repository first on the import path, with no network, and must not write into the repository. Use only what the example scripts use to set things up (for Django: settings.configure with an in-memory SQLite database, as in the examples). Copy their set-up code where it fits.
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

Output exactly this JSON shape:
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

EXAMPLE SCRIPTS (from an earlier reproduction of the issue on this repository; they run in this environment):
<<<
{EXAMPLES}
>>>
