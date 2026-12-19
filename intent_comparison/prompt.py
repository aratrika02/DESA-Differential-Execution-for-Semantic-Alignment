"""Prompt for comparing two extracted intents with a SWE-bench issue."""

from __future__ import annotations

import json


PROMPT_VERSION = "issue-intent-alignment-v7"

SYSTEM = """You judge whether two anonymous software-patch intent descriptions
semantically align with a supplied issue report. Be impartial between arm A and
arm B. Ground every conclusion in the supplied text, and do not infer which arm
is a reference solution."""

TEMPLATE = """Compare two independently extracted patch intents with the issue
they were written to address.

Evidence authority:
- The problem statement is the primary specification of the reported problem.
- Hints are supplementary. They may clarify examples, constraints, or context,
  but they must not override the problem statement or turn one implementation
  detail into a requirement unless the problem statement supports it.
- The intent descriptions are the only evidence about the patches. Do not
  reconstruct unseen code or use outside knowledge of the repository.

Judging rules:
- Judge semantic purpose and behavioral rule, not textual similarity.
- Do not reward an intent merely for being longer or more detailed.
- Reconstruct the complete behavioral state space implied by the issue before
  rating either arm. For an existing option or API this includes, when relevant:
  absent/default/OFF, present-without-an-argument/ON, explicit-value or named
  selection, empty input, and previously valid fallback behavior.
- Adding a requested state does not preserve the issue's central intent if it
  breaks another previously valid state. Unless the issue explicitly requests a
  breaking change, preserving existing default and negative/OFF behavior is a
  material compatibility requirement even when the issue focuses on the new
  positive/ON behavior.
- Read each intent's entire limitations and uncertainties, not only its opening
  summary. If an intent reports that the described patch can raise, select the
  wrong value, or fail in a baseline state, include that evidence in the rating.
- When one arm explicitly handles a material state and the other omits it or its
  own intent identifies a failure there, do not call both fully aligned. Rate the
  weaker arm partially_aligned (or uncertain if the failure is genuinely
  unresolved) and select the stronger arm as more aligned.
- Trace the issue's full causal chain, including its title, triggering
  conditions, intermediate calls, and data flow. Do not assume that the arm
  modifying the final line in a traceback is more aligned merely because the
  exception surfaces there. A root-cause fix may intervene earlier, while a
  broad workaround may intervene at the failure site.
- Conversely, do not reject an arm merely because its extracted intent uses
  lower-level vocabulary than the issue. Connect symbols and contracts when the
  issue itself shows that connection. If the supplied evidence supports both a
  root-cause interpretation and a symptom-level interpretation but cannot rank
  them reliably, use both_aligned or uncertain rather than manufacturing a
  preference from source-location proximity.
- A broader intent may still align when it contains the issue's required behavior
  and does not contradict it.
- Map the issue onto the arms. Before rating, note every function, method,
  attribute and code line the issue names, including every traceback frame and
  the source line it quotes. If an arm's intent says the patch changes a symbol
  or attribute that appears there (for example a property read in the failing
  expression), that arm intervenes on the shown causal chain: say so, and do not
  call it unrelated. A change upstream of the failing line that alters a value
  that line reads is a root-cause candidate even if the intent does not spell
  out the link, so do not rate it not_aligned for that reason. Decide whether
  it fixes the reported case only as far as the two intents and the issue show;
  if they cannot settle it, rate that arm uncertain, say what is missing, and
  move on. Do not try to resolve it from outside knowledge.
- Be decisive. Check each material state once. When the supplied texts leave a
  question open, record it as uncertain instead of re-deliberating it.
- Classify every limitation an intent reports. (1) A defect the intent derives
  from code it describes (for example: state is written to an object that is then
  discarded, a value is overwritten, a branch can never be reached, a name may
  be undefined, an input type is mis-handled) is a FAILURE of the behavior it
  affects, even when the intent hedges it as inference. (2) A doubt about code
  the intent says it was not shown, or about runtime behavior static analysis
  cannot see, is a VERIFICATION GAP: it lowers confidence but is not a failure.
  If the intent itself shows that a suspected defect does not occur (for
  example the name is imported), it is neither.
- Judge both arms by the same standard. Classify the same kind of limitation the
  same way for A and B. Do not credit an arm for handling a state when its own
  intent says that handling may not take effect. Do not derive a failure for one
  arm from your own reasoning about library behavior unless you apply the same
  reasoning to the other arm and say so; if both arms behave the same in a
  state, that state does not separate them.
- Distinguish an aligned intent from a correct implementation. A limitation or
  defect mentioned in an intent matters only when it changes or fails a material
  behavior required by the issue.
- Use "partially_aligned" when an arm addresses the issue but misses, narrows,
  broadens incompatibly, or contradicts a material requirement.
- Use "not_aligned" when it addresses a substantially different problem.
- Use "uncertain" when the supplied texts do not support a reliable decision.
- The relative verdict compares the arms; it is not a quality grade. Use
  "both_aligned" when no material state separates the arms, including when
  both are partially_aligned because they share the same gap (name the shared
  gap in reason). Use "neither_aligned" only when both arms are not_aligned.
  Use "uncertain" only when you cannot tell whether some state separates them. Use "a_more_aligned" or
  "b_more_aligned" only when one is materially closer to the issue. Use
  "neither_aligned" when neither is aligned.
- For an issue that extends an existing option or API, each arm's evidence must
  address both the newly requested state and the preserved default/OFF state.
- In reason, name the material states you checked and explain any state that
  separates the arms. For each arm, list the failures (category 1 above) you
  counted and the verification gaps you discounted. When a traceback is supplied, also state whether each arm
  targets a cause in the shown chain or only the terminal failure site.
- Evidence excerpts must be short, exact excerpts from the supplied problem
  statement or intent. Explanations must say how the excerpts support the rating.
- Copy each excerpt as ONE contiguous substring from its named INPUT JSON field.
  issue_excerpt must come ONLY from problem_statement. intent_excerpt must come
  ONLY from the matching anonymous_intent_a or anonymous_intent_b. Code comments,
  docstrings, and examples mentioned inside an intent are NOT issue quotations.
- Do not paraphrase quotations, rearrange clauses, combine fragments with
  ellipses, or replace code arguments with (...). Prefer short intact clauses.
- For preservation states, quote the issue's relevant requirement or triggering
  condition and the intent's preservation evidence. If the issue does not state
  a preservation requirement explicitly, identify that inference in explanation;
  never present an old-code comment as if the issue had said it.
- Before returning, check EVERY excerpt against its named source. If you cannot
  support an evidence item's claim, omit that item and reconsider the rating and
  confidence; do not invent a source quotation to preserve a preferred verdict.

Return exactly one JSON object with this shape and no surrounding prose:

{{
  "arm_a": {{
    "alignment": "aligned|partially_aligned|not_aligned|uncertain",
    "evidence": [
      {{
        "issue_excerpt": "short exact excerpt from the problem statement",
        "intent_excerpt": "short exact excerpt from intent A",
        "explanation": "why these excerpts match or differ"
      }}
    ]
  }},
  "arm_b": {{
    "alignment": "aligned|partially_aligned|not_aligned|uncertain",
    "evidence": [
      {{
        "issue_excerpt": "short exact excerpt from the problem statement",
        "intent_excerpt": "short exact excerpt from intent B",
        "explanation": "why these excerpts match or differ"
      }}
    ]
  }},
  "relative_verdict": "both_aligned|a_more_aligned|b_more_aligned|neither_aligned|uncertain",
  "reason": "concise evidence-grounded reason for the relative verdict",
  "hints_effect": {{
    "used": false,
    "changed_verdict": false,
    "hint_excerpt": "short exact excerpt from hints when used, otherwise empty",
    "summary": "how the hints affected the judgment, or why they did not"
  }},
  "confidence": "high|medium|low"
}}

Set hints_effect.used to false and hint_excerpt to an empty string when the
hints are empty or do not contribute to the judgment. If a hint contributes,
hint_excerpt must be a short exact excerpt from hints_text.

INPUT JSON

{payload}
"""


def build_prompt(
    problem_statement: str,
    hints_text: str,
    intent_a: str,
    intent_b: str,
) -> str:
    """Build one anonymous, issue-grounded intent-comparison prompt."""
    return TEMPLATE.format(
        payload=json.dumps(
            {
                "problem_statement": problem_statement,
                "hints_text": hints_text,
                "anonymous_intent_a": intent_a,
                "anonymous_intent_b": intent_b,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
