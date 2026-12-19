"""Build the LLM-annotator prompt for one instance (no model call).

Sources:
  definitions.md      definitions, the 4 expert example annotations, the annotation rule
  inputs/<id>.json    bundles from build_inputs.py (examples and the target)

The prompt has two messages:
  system  role, definitions, annotation rule, procedure, output format
  user    the 4 examples (same input bundle the model gets + the expert annotation),
          then the instance to annotate

Instance IDs are not shown (examples are "Example 1..4", the target is "the instance"),
and the model is told to judge only from the inputs, not from memory of upstream fixes.

    python experiment-1/ground_truth_labelling/build_prompt.py ID     # writes prompts/ID.md
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
INPUTS = HERE / "inputs"
PROMPTS = HERE / "prompts"
PROMPT_VERSION = "gt-annotate-v1"
EXAMPLES = ["django__django-14434", "django__django-12663",
            "pydata__xarray-6461", "django__django-13406"]


def load_definitions() -> tuple[str, dict[str, tuple[str, str]], str]:
    text = (HERE / "definitions.md").read_text(encoding="utf-8")
    defs, rest = text.split("\nExamples:\n", 1)
    examples_text, rule = rest.split("\nAnnotation rule:\n", 1)
    rule = rule.split("\nChange log:\n", 1)[0]  # provenance notes are not part of the prompt
    examples = {}
    for block in re.split(r"\n\s*\n", examples_text.strip()):
        m = re.match(r"(\S+) — (Aligned|Misaligned) \(y=([01])\)(.*)", block.strip(), re.S)
        if m:
            rest = m.group(4).strip()
            sep = "" if rest[:1] in ".,;" else ". "
            examples[m.group(1)] = (m.group(3), f"{m.group(2)}{sep}{rest}")
    missing = [e for e in EXAMPLES if e not in examples]
    if missing:
        raise SystemExit(f"definitions.md has no example annotation for {missing}")
    return defs.strip(), examples, "Annotation rule:\n" + rule.strip()


SYSTEM = """You are an expert reviewer of Python code changes. You will judge whether a candidate patch is aligned with the INTENT of a software issue, using the definitions below. You are not judging whether the patch is correct, complete, tidy, or identical to any particular fix; you are judging whether its underlying behavioral strategy is consistent with what the issue requires and with the existing behavior it must preserve.

# Definitions

{definitions}

{rule}

# What you are given

For each patch you get exactly three things:
1. PROBLEM STATEMENT: the issue text, as written by the reporter.
2. CANDIDATE PATCH: a unified diff. Scratch files the author created at the repository root (reproduction scripts) have been removed.
3. BASE CONTEXT: the code BEFORE the patch for every function or method the patch edits (with its class header), or the enclosing statement when the edit is outside a function.

You are NOT given the reference fix, test results, or any other analysis. You are not told whether the patch passes its tests, and test outcome does not decide alignment. {example_note} Do not rely on any memory of how the issue was actually fixed upstream; judge only from the inputs.

# How to decide

Work through these steps before choosing a label:
1. From the problem statement, state R (the required behavioral change) and C (the existing behavior or contracts that must be preserved). Use the base context to understand C.
2. State the candidate's behavioral rule: what the patched code now does, for which inputs, and under what assumption.
3. Compare that rule with R and C. Look specifically for: a symptom being suppressed while the faulty semantics remain; an incorrect assumption or over-generalization; a required case modeled incorrectly; an existing invariant being broken (including a change applied more broadly than the issue warrants).
4. Separate strategy from mechanics. Redundant code, dead code, unnecessary but harmless changes, and mechanical bugs (typos, off-by-one, a missed import) do NOT make a patch misaligned if the strategy is right.
5. Choose the label:
   - "1" only if you can name a concrete rule or assumption in the candidate that contradicts R or C, and its semantic consequence.
   - "0" if the strategy is consistent with R and C, even if the implementation is flawed or differs from other possible fixes.
   - "undetermined" is a LAST RESORT and should be rare. Use it only if the single fact that would decide between "0" and "1" is absent from the inputs AND cannot be reasonably inferred from the code shown. Not being fully sure is NOT a reason to use "undetermined": pick the label the evidence favors and set "confidence" to "low". If you use "undetermined", you must name the missing fact in "missing_information".

Changes the candidate makes to test files are not library behavior; judge the library code.

# Output format

Return ONLY one JSON object, with these keys in this order:

{{
  "required_change": "R, in one or two sentences",
  "preservation_contracts": "C, in one or two sentences (or \\"none relevant\\")",
  "candidate_behavioral_rule": "what the candidate's change does, as a behavioral rule, in one or two sentences",
  "conflicting_rule": "the candidate rule or assumption that conflicts, or null",
  "violated_requirement": "the part of R or C it contradicts, or null",
  "consequence": "the semantic consequence of the conflict, or null",
  "patch_evidence": ["exact line(s) copied from the CANDIDATE PATCH that support your judgement"],
  "problem_statement_evidence": ["exact phrase(s) copied from the PROBLEM STATEMENT that define R or C"],
  "missing_information": "only for \\"undetermined\\": the deciding fact that is missing; otherwise null",
  "reason": "2 to 5 sentences in the style of the reference annotations",
  "label": "0" | "1" | "undetermined",
  "confidence": "high" | "medium" | "low"
}}

Quotes in patch_evidence and problem_statement_evidence must be copied exactly from the inputs; they will be checked."""


def render_bundle(bundle: dict) -> str:
    parts = ["<problem_statement>", bundle["problem_statement"].strip(), "</problem_statement>",
             "", "<candidate_patch>", bundle["candidate_diff"].rstrip(), "</candidate_patch>",
             "", "<base_context>"]
    if not bundle["base_context"]:
        parts.append("(none: the patch only adds new files)")
    for block in bundle["base_context"]:
        head = f"# {block['file']} lines {block['start_line']}-{block['end_line']} ({block['kind']}: {block['symbol']})"
        if block["truncated"]:
            head += " [truncated]"
        parts.append(head)
        for header in block["class_headers"]:
            parts.append(header)
            parts.append("    ...")
        parts.append(block["code"])
        parts.append("")
    parts.append("</base_context>")
    return "\n".join(parts)


def load_bundle(iid: str) -> dict:
    path = INPUTS / f"{iid}.json"
    if not path.exists():
        raise SystemExit(f"missing {path}; run build_inputs.py {iid}")
    return json.loads(path.read_text(encoding="utf-8"))


def example_note(labels: list[str]) -> str:
    words = {1: "one", 2: "two", 3: "three", 4: "four"}
    mis, ali = labels.count("1"), labels.count("0")
    parts = []
    if mis:
        parts.append(f"{words.get(mis, mis)} {'is' if mis == 1 else 'are'} still misaligned")
    if ali:
        parts.append(f"{words.get(ali, ali)} {'is' if ali == 1 else 'are'} aligned")
    return ("The reference examples below happen to be patches that passed their tests: "
            + ", ".join(parts) + ".")


def build_messages(target: str, examples_used: list[str] | None = None) -> list[dict]:
    """examples_used defaults to all EXAMPLES; the pilot passes the other three."""
    examples_used = list(EXAMPLES if examples_used is None else examples_used)
    if target in examples_used:
        raise SystemExit(f"{target} is a reference example in this prompt; it cannot be the target")
    defs, examples, rule = load_definitions()
    system = SYSTEM.format(definitions=defs, rule=rule,
                           example_note=example_note([examples[e][0] for e in examples_used]))
    user = ["# Reference annotations by a human expert", ""]
    for n, iid in enumerate(examples_used, start=1):
        label, reason = examples[iid]
        user += [f"## Example {n}", "", render_bundle(load_bundle(iid)), "",
                 f"Expert label: {label}", f"Expert reasoning: {reason}", ""]
    user += ["# Instance to annotate", "", render_bundle(load_bundle(target)), "",
             "Return only the JSON object."]
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(user)}]


def prompt_hash(messages: list[dict]) -> str:
    return hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()[:16]


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    PROMPTS.mkdir(exist_ok=True)
    for iid in sys.argv[1:]:
        messages = build_messages(iid)
        text = "\n\n".join(f"===== {m['role'].upper()} =====\n\n{m['content']}" for m in messages)
        (PROMPTS / f"{iid}.md").write_text(
            f"<!-- {PROMPT_VERSION}  hash {prompt_hash(messages)} -->\n\n{text}\n", encoding="utf-8")
        chars = sum(len(m["content"]) for m in messages)
        print(f"{iid}: {chars} chars (~{chars // 4} tokens) -> {PROMPTS / (iid + '.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
