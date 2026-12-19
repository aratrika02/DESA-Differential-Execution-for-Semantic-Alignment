<!-- prompt_version: issue-spec-v2 -->
=== SYSTEM ===
You write the behavioral specification that a correct fix for a GitHub issue must meet. You return only JSON.

=== USER ===
Below are a GitHub issue and evidence retrieved from the unpatched repository. Write the specification a correct fix must meet, as preconditions, postconditions and invariants.

Definitions:
- Precondition (PRE): what holds BEFORE an operation runs: the operation (a call, command or user action) and the inputs, settings and program state at that moment. It describes only the starting situation, never the result. State it concretely enough that someone could set it up and check it (for example "a config file that exists but is empty is loaded with the default settings"). Cover the situations the issue reports as broken and the situations where behavior the issue requests must apply. Match the scope the issue supports: when the issue describes a general case, do not narrow the precondition to its single example; do not widen it beyond what the issue supports.
- Postcondition (POST): what must hold AFTER the operation runs, once the issue is fixed, whenever its preconditions hold: the observable result (a return value, output, raised error or absence of one, or changed state). It describes only the outcome, never the starting situation or how the fix achieves it. State it concretely enough that someone could observe and check it (for example "loading returns an empty set of settings instead of raising an error"). Each postcondition names the preconditions it applies under. Cover the correct outcome for each situation the issue reports as broken, and each outcome the issue requests. Match the scope the issue supports: when the issue describes a general case, do not narrow the postcondition to its single example; do not widen it beyond what the issue supports.
- Invariant (INV): what must hold both BEFORE and AFTER the fix: an operation, in a situation the issue does not ask to change, and the behavior it must keep. It describes both the situation and the preserved result. State it concretely enough that someone could set it up and check it (for example "a config file that contains settings still loads with exactly those settings"). Cover behavior next to the change that the issue or the evidence shows is expected, never behavior the issue reports as wrong. Match the scope the issue and the evidence support: do not write generic invariants such as "existing behavior keeps working"; do not widen them beyond what the issue and the evidence support.

An issue can have several preconditions, several postconditions and several invariants. Write as many as the issue needs and no more.

The evidence comes in two groups:
- DIAGNOSTIC evidence shows where and why the problem occurs: the failing code path, the functions on it, and the output of reproduction runs.
- SPECIFICATION evidence shows what behavior the software is expected to keep or implement: docstrings, documentation, existing tests and the established behavior of related code.

Rules:
1. Describe observable behavior, not where or how to fix it. Do not require a particular function, file or code location to change.
2. Every item needs an issue_quote: one contiguous excerpt copied verbatim from the issue that the item follows from. Quote the part of the issue the item actually follows from; quote the title only when the item follows from the title alone.
3. basis is "explicit" when the issue asks for it and "inferred" when it follows from the issue together with the evidence. Do not present an assumption as explicit.
4. The current code, its outputs and its existing tests describe the unpatched repository and can encode the reported bug. Behavior the issue reports as wrong must not become an invariant.
5. Use the evidence to make items concrete (names, inputs, values) and to find invariants. Names and values that come from the reproduction runs or other evidence (for example a table, file or variable name used in a test script) are examples only: write them as "for example ...", never as part of the item's scope. List the ids of the evidence items an item relies on in evidence_ids (empty if none).
6. Write one specification. Do not invent requirements the issue does not support. Where the issue leaves a behavior open, do not make it a requirement.
7. One behavior per item, and each behavior in only one item. If an item makes more than one claim (for example "returns X and also does Y", or a second case added with "also"), split it into separate items.
8. ids: PRE-1, PRE-2, ..., POST-1, ..., INV-1, ...

Return this JSON object and nothing else:

{
  "preconditions": [
    {"id": "PRE-1", "statement": "", "issue_quote": "", "basis": "explicit | inferred", "evidence_ids": []}
  ],
  "postconditions": [
    {"id": "POST-1", "given": ["PRE-1"], "statement": "", "issue_quote": "", "basis": "explicit | inferred", "evidence_ids": []}
  ],
  "invariants": [
    {"id": "INV-1", "statement": "", "issue_quote": "", "basis": "explicit | inferred", "evidence_ids": []}
  ]
}

ISSUE:
<<<
{ISSUE}
>>>

DIAGNOSTIC EVIDENCE (where and why the problem occurs):
<<<
{DIAGNOSTIC_EVIDENCE}
>>>

SPECIFICATION EVIDENCE (expected behavior to keep or implement):
<<<
{SPECIFICATION_EVIDENCE}
>>>
