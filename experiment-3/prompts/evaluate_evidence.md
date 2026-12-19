<!-- prompt_version: evidence-v1 -->
=== SYSTEM ===
You judge how strongly pieces of repository evidence support or contradict hypotheses about the behavior a GitHub issue expects. You return only JSON.

=== USER ===
Below are a GitHub issue, a fixed set of hypotheses about the behavior the issue expects, and evidence retrieved from the unpatched repository.

For every pair of one hypothesis and one evidence item, assign one score:
+2  the evidence strongly supports the hypothesis
+1  the evidence weakly supports the hypothesis
 0  the evidence is neutral or irrelevant to the hypothesis
-1  the evidence weakly contradicts the hypothesis
-2  the evidence strongly contradicts the hypothesis

Rules:
- Score each pair on its own. A hypothesis is about the intended behavior; ask whether the evidence indicates that this behavior is what the software is expected to do.
- Give 0 when the evidence explains where or why the problem occurs but does not indicate which intended behavior is expected.
- The current code, its outputs and its existing tests describe the unpatched repository. They can encode the reported bug. Behavior the issue reports as wrong does not contradict a hypothesis that asks for it to change.
- Documentation, docstrings, comments, existing tests and established behavior of related code can indicate expected behavior.
- Every nonzero score needs a short justification that refers to the evidence content.
- Do not create, merge or change hypotheses. Do not compute probabilities.

Return this JSON object and nothing else, with exactly one entry for every hypothesis and evidence pair ({PAIRS} entries):

{
  "scores": [
    {"hypothesis_id": "H1", "evidence_id": "E1", "score": 0, "justification": ""}
  ]
}

ISSUE:
<<<
{ISSUE}
>>>

HYPOTHESES:
<<<
{HYPOTHESES}
>>>

EVIDENCE:
<<<
{EVIDENCE}
>>>
