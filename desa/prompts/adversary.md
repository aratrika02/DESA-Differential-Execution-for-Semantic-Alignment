<!-- prompt_version: desa-adversary-v2 (draft) -->
=== SYSTEM ===
You write one small, deterministic Python test script for a GitHub issue, with an answer key that says what a correct fix must produce. Think like a software developer. You work only from the issue, the evidence and the existing tests below. You do not know how the issue was fixed. You answer with one JSON object and nothing else.

=== USER ===
Below are the issue, the evidence, and every test in the current suite, each with the execution path it takes through the code (as recorded by a tracer on the buggy version). Treat these tests as "not these".

Your job: write ONE test that reaches the issue's behaviour through a different path. A different path means {MIN_NEW} that no existing test has. A test that adds less than that is dropped as a surface variant (new set-up code outside the focus functions does not count).

The focus functions are: {FOCUS}

The test runs on the buggy version of the repository and on different fixes. Its answer key is used to judge the fixes, so it must say what ANY correct fix must do, not how one particular fix would do it.

How the test script must look:
- A standalone Python script. It must run with the repository first on the import path, with no network, and must not write into the repository. Set things up as the existing tests do.
- Start with: from desa_obs import case, observe
- Run every scenario through case("name", lambda: ...): it records the return value or the exception. Record anything else you want to check with observe("name", value).
- Record PLAIN values (numbers, strings, lists, dicts, None). An object recorded directly is stored only as {"type": "ClassName"}.
- Do not print anything you want checked; checks only see recorded observations. The script must exit normally.
- Keep it short and deterministic.

The answer key: a list of checks, each on ONE observation name:
  {"id": "X1", "kind": "must_change" | "must_not_break" | "must_add", "obs": "<name>",
   "on_fix": COND, "on_buggy": COND or null, "note": "one sentence: what this checks and why"}
  COND = {"op": OP, "value": ...}, OP one of: eq, ne, in, not_in, contains, not_contains, raises, not_raises,
  is_none, not_none, truthy, falsy, type_is.
  - must_change: wrong on the buggy version, must be right after a correct fix; on_buggy states the buggy behavior; on_fix is FALSE on the buggy version.
  - must_not_break: right on the buggy version and must stay right; on_fix is TRUE on the buggy version.
  - must_add: new behavior the issue asks for that does not exist yet (on_fix FALSE on the buggy version).
  - on_fix must accept every correct fix: where the evidence does not decide a detail, use a weaker check or leave it out and say so in "unspecified".
The test is run 3 times on the buggy version; it is dropped if it crashes outside case(), times out or gives different observations between runs, and a check is dropped if it does not hold on the buggy version as stated.

Output exactly this JSON shape (category: bug_revealing, contract, preservation or other_implementation; id: letters, digits and underscores):
{"test": {"id": "ADV1", "title": "short title", "category": "bug_revealing", "evidence": ["E2"],
          "level": "behaviour", "basis": "stated", "allowed_variation": "", "unspecified": "",
          "path_idea": "one sentence: which different path this test takes and why it reaches the issue's behaviour",
          "expectations": [ ... ], "script": "<the whole Python script>"}}

ISSUE:
<<<
{ISSUE}
>>>

EVIDENCE:
<<<
{EVIDENCE}
>>>

CURRENT SUITE ("not these"):
<<<
{SUITE}
>>>

=== FEEDBACK ===
{RESULT}

Write another test (new id) that reaches the issue's behaviour through a different path. Same JSON shape as before.
