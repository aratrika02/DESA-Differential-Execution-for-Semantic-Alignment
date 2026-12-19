"""Experiment E (evidence only): experiment D without the agent's reasoning (Experiment 2).

Ablation of experiment D: the same input records (outputs/reasoning_evidence_inputs/<id>.json,
read only) and the same judge design, but the prompt carries only the problem statement,
specification, PATCH, BASE_CODE and STATIC_EVIDENCE - no reasoning blocks and no FINAL. The verdict
is computed with experiment A's decide_verdict.decide (rule reasoning-drift-v1), unchanged.

Original notes from experiment A's runner:

Step 4  load each input record (outputs/reasoning_inputs/<id>.json) and check its
        specification; a malformed spec is recorded as a preparation error, never sent.
Step 5  one judge call per instance: fixed system prompt (judge_prompt.txt), fixed input
        order (problem statement, specification, R001..., FINAL), temperature 0, JSON
        output. The instance ID and the label are never sent.
Step 6  validate the answer (validate_output.py). At most one format repair (invalid JSON +
        errors + schema only) and one contextual repair (full input + previous answer +
        errors, for the listed items only). Still invalid -> judge_output_failure.
        FIX/RULE/STATE/PRES are assessed under "requirements"; AMB items are reported under
        "ambiguities" (agent_position, no label) and never affect the verdict.
        A failed call (truncation, network error) is tried at most twice; if both attempts
        fail the instance is recorded as call_failed (a pipeline failure, not a verdict).

Writes outputs/reasoning_drift/<id>.json with the raw and parsed answers, every repair,
the validation result, the judge settings, and the validated record merged with the spec.
The final verdict is not computed here.

Usage (from the SDSL root):
    python experiment-2/evidence_only/run_judge.py --model <openrouter-id> --set dev
    python experiment-2/evidence_only/run_judge.py --model <id> --set eval
    python experiment-2/evidence_only/run_judge.py --model <id> ID [ID ...]
    python experiment-2/evidence_only/run_judge.py --model <id> --set dev --dry-run
The model can also be set with the environment variable JUDGE_MODEL instead of --model.

Options:
    --reasoning   reasoning effort sent to OpenRouter (default: none sent)
    --max-tokens  completion budget, including reasoning (default 32000)
    --force       ignore cached responses
    --dry-run     check inputs and build prompts only; no model call, nothing written
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent              # experiment-2/evidence_only/
EXP = HERE.parent                                   # experiment-2/
ROOT = EXP.parent                                   # SDSL/
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(EXP / "reasoning_drift"))   # experiment A's validator and verdict rule

import validate_output as vo  # noqa: E402
from decide_verdict import decide  # noqa: E402

# Experiment A's validator suggests "(use R001... or FINAL)" for a bad evidence ID; E has no
# reasoning blocks, so point repairs at E's own IDs instead (A's validator itself is unchanged).
_validate_a = vo.validate


def _validate_e(*args, **kwargs):
    problems = _validate_a(*args, **kwargs)
    for p in problems:
        p["message"] = p["message"].replace("(use R001... or FINAL)", "(use PATCH, BASE_CODE or STATIC_EVIDENCE)")
    return problems


vo.validate = _validate_e
from intent_comparison.transport import call_openrouter  # noqa: E402

PROMPT_VERSION = "evidence-only-judge-v1"   # reasoning-evidence-judge-v1 with the reasoning and FINAL removed (2026-10-30)
TEMPLATE = (HERE / "judge_prompt.txt").read_text(encoding="utf-8")
# The template's instructions go in the system message and its "## Material to evaluate"
# section, with the placeholders filled, in the user message; the text and order are unchanged.
_MARK = "## Material to evaluate"
SYSTEM = TEMPLATE[:TEMPLATE.index(_MARK)].rstrip() + "\n"
MATERIAL = TEMPLATE[TEMPLATE.index(_MARK):]
INPUTS = EXP / "outputs" / "reasoning_evidence_inputs"
OUT = EXP / "outputs" / "evidence_only"
BATCHES = EXP / "exp_population" / "batches"
CACHE = ROOT / "cache" / "evidence_only" / "llm"
SETS = {"dev": ["batch_00", "batch_01"],
        "eval": ["batch_02", "batch_03", "batch_04", "batch_05", "batch_06"]}
SETS["all"] = SETS["dev"] + SETS["eval"]

SCHEMA = SYSTEM[SYSTEM.index("{\n  \"agent_problem\""):].strip()   # the output schema in the prompt

FORMAT_REPAIR_SYSTEM = (
    "You fix the JSON structure of an evaluation answer. Correct only the JSON structure "
    "and validation errors. Preserve the original substantive assessments, evidence, and "
    "explanations. Do not reconsider the judgment. Do not add specification IDs that are "
    "missing. Return valid JSON only.")


# --------------------------------------------------------------------------- Step 4/5 input

def render_input(record: dict) -> str:
    """Fill the template's material section: problem statement, specification, reasoning
    blocks (R001: ...), FINAL. No instance ID. One pass, so text inside the material that
    looks like a placeholder is never substituted."""
    values = {
        "problem_statement": record["problem_statement"],
        "specifications": json.dumps(record["specifications"], indent=2, ensure_ascii=False),
        "patch": record["candidate_diff"].rstrip(),
        "base_code": render_base(record["base_context"]),
        # serialised exactly as the intent extractor received it (intent/prompt.py)
        "static_evidence": json.dumps(record["static_evidence"], indent=2, sort_keys=True),
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], MATERIAL)


def render_base(blocks: list[dict]) -> str:
    """Base code as experiment 1 showed it to the annotator."""
    if not blocks:
        return "(none: the patch only adds new files)"
    parts = []
    for block in blocks:
        head = f"# {block['file']} lines {block['start_line']}-{block['end_line']} ({block['kind']}: {block['symbol']})"
        if block["truncated"]:
            head += " [truncated]"
        parts.append(head)
        for header in block["class_headers"]:
            parts.append(header)
            parts.append("    ...")
        parts.append(block["code"])
        parts.append("")
    return "\n".join(parts).rstrip()


def ids_for(names: list[str]) -> list[str]:
    ids = []
    for batch in names:
        ids += [l.strip() for l in (BATCHES / f"{batch}.txt").open() if l.strip()]
    return ids


# --------------------------------------------------------------------------- calls

CALL_ATTEMPTS = 2   # a failed call (truncation, network error) is tried at most twice


def call(prompt: str, system: str, variant: str, args) -> str:
    last = None
    for attempt in range(1, CALL_ATTEMPTS + 1):
        try:
            return call_openrouter(prompt, system=system, model=args.model,
                                   reasoning_effort=args.reasoning, prompt_version=PROMPT_VERSION,
                                   cache_dir=CACHE, max_tokens=args.max_tokens, force=args.force,
                                   variant=variant).text
        except RuntimeError as exc:
            last = exc
            print(f"    {variant} call attempt {attempt}/{CALL_ATTEMPTS} failed: {exc}", flush=True)
    raise RuntimeError(f"{variant} call failed {CALL_ATTEMPTS} times; last error: {last}")


def format_repair(raw: str, problems: list[dict], args) -> str:
    errors = "\n".join(f"- {p['message']}" for p in problems)
    prompt = (f"# Invalid answer\n\n{raw}\n\n# Validation errors\n\n{errors}\n\n"
              f"# Required output schema\n\n{SCHEMA}\n\nReturn the corrected JSON object only.")
    return call(prompt, FORMAT_REPAIR_SYSTEM, "format-repair", args)


def context_repair(user: str, previous: dict, problems: list[dict], args) -> tuple[str, list[str]]:
    targets = sorted({p["target"] for p in problems if p["target"]})
    errors = "\n".join(f"- {p['message']}" for p in problems)
    wanted = []
    for t in targets:
        if t.startswith("req:"):
            wanted.append(f"- requirement {t[4:]}: return {{\"id\", \"assessment\", \"evidence_ids\", "
                          "\"explanation\"}} inside \"requirements\"")
        elif t.startswith("amb:"):
            wanted.append(f"- ambiguity {t[4:]}: return {{\"id\", \"agent_position\", \"evidence_ids\", "
                          "\"explanation\"}} inside \"ambiguities\"")
        elif t.startswith("check:"):
            wanted.append(f"- holistic check {t[6:]}: return {{\"value\", \"evidence_ids\", "
                          "\"explanation\"}} inside \"holistic_checks\"")
        else:
            wanted.append(f"- {t}")
    prompt = (f"{user}\n\n# Your previous answer\n\n{json.dumps(previous, indent=2, ensure_ascii=False)}"
              f"\n\n# Validation errors\n\n{errors}\n\n# What to return\n\nAssess ONLY the items "
              "below, using the rules above and the material to evaluate. Return a JSON object "
              "that contains only these items:\n" + "\n".join(wanted))
    return call(prompt, SYSTEM, "context-repair", args), targets


# --------------------------------------------------------------------------- one instance

def judge_one(iid: str, args) -> dict:
    record = json.loads((INPUTS / f"{iid}.json").read_text(encoding="utf-8"))
    specs = record["specifications"]
    req_ids = [s["id"] for s in specs if s.get("type") != "AMB"]
    amb_ids = [s["id"] for s in specs if s.get("type") == "AMB"]
    block_ids = {"PATCH", "BASE_CODE", "STATIC_EVIDENCE"}   # no reasoning blocks, no FINAL
    user = render_input(record)
    out = {
        "instance_id": iid,
        "status": None,
        "judge": {"model": args.model, "reasoning": args.reasoning, "temperature": 0,
                  "max_tokens": args.max_tokens, "prompt_version": PROMPT_VERSION,
                  "prompt_sha256": hashlib.sha256(TEMPLATE.encode("utf-8")).hexdigest(),
                  "input_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest()},
        "raw_response": None, "parsed_response": None,
        "repairs": [], "repair_used": False,
        "validation_errors": [], "judge_output": None,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
    }

    # Step 4.2: the specification is ground truth; never repaired by the judge
    prep = vo.spec_errors(specs)
    if prep:
        out.update(status="preparation_error", validation_errors=prep)
        return out

    # Step 5: judge call
    try:
        raw = call(user, SYSTEM, "judge", args)
    except RuntimeError as exc:
        out.update(status="call_failed", validation_errors=[str(exc)])
        return out
    out["raw_response"] = raw
    resp, parse_error = vo.parse_strict(raw)
    out["parsed_response"] = resp

    # Step 6: validate, format repair once, contextual repair once
    format_used = False
    if resp is None:
        problems = [{"kind": "format", "target": None, "message": parse_error}]
    else:
        problems = vo.validate(resp, req_ids, amb_ids, block_ids)
    if any(p["kind"] == "format" for p in problems) or resp is None:
        fmt = [p for p in problems if p["kind"] == "format"]
        try:
            fixed_raw = format_repair(raw, fmt, args)
        except RuntimeError as exc:
            out["repairs"].append({"type": "format", "errors": [p["message"] for p in fmt],
                                   "raw_response": None, "call_error": str(exc)})
            out.update(status="judge_output_failure", repair_used=True,
                       validation_errors=[p["message"] for p in problems])
            return out
        format_used = True
        out["repairs"].append({"type": "format", "errors": [p["message"] for p in fmt],
                               "raw_response": fixed_raw})
        before = resp
        resp, parse_error = vo.parse_strict(fixed_raw)
        problems = ([{"kind": "format", "target": None, "message": parse_error}] if resp is None
                    else vo.validate(resp, req_ids, amb_ids, block_ids))
        if before is not None and resp is not None:
            problems += [{"kind": "format", "target": None, "message": m}
                         for m in vo.judgement_changes(before, resp)]

    if resp is not None and problems and all(p["kind"] == "context" for p in problems):
        try:
            partial_raw, targets = context_repair(user, resp, problems, args)
        except RuntimeError as exc:
            out["repairs"].append({"type": "context", "errors": [p["message"] for p in problems],
                                   "raw_response": None, "call_error": str(exc)})
            out.update(status="judge_output_failure", repair_used=True,
                       validation_errors=[p["message"] for p in problems])
            return out
        entry = {"type": "context", "errors": [p["message"] for p in problems],
                 "targets": targets, "raw_response": partial_raw}
        out["repairs"].append(entry)
        partial, parse_error = vo.parse_strict(partial_raw)
        if partial is None:
            problems = [{"kind": "context", "target": None,
                         "message": f"contextual repair: {parse_error}"}]
        else:
            resp = vo.merge_partial(resp, partial, targets)
            entry["merged_response"] = resp
            problems = vo.validate(resp, req_ids, amb_ids, block_ids)

    out["repair_used"] = bool(out["repairs"])
    if resp is None or problems:
        out.update(status="judge_output_failure",
                   validation_errors=[p["message"] for p in problems])
        return out
    out.update(status="valid", judge_output=vo.merge_with_specs(resp, specs))
    return out


def judge_and_decide(iid: str, args) -> dict:
    result = judge_one(iid, args)
    result.update(decide(result))     # experiment A's rule, unchanged
    return result


# --------------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("instance_id", nargs="*")
    parser.add_argument("--set", choices=sorted(SETS))
    parser.add_argument("--model", default=os.environ.get("JUDGE_MODEL"),
                        help="OpenRouter model id (or set JUDGE_MODEL)")
    parser.add_argument("--reasoning", default=None,
                        choices=["none", "minimal", "low", "medium", "high"])
    parser.add_argument("--max-tokens", type=int, default=32000)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ids = list(args.instance_id) + (ids_for(SETS[args.set]) if args.set else [])
    if not ids:
        parser.error("give instance IDs or --set dev|eval|all")
    if not args.model and not args.dry_run:
        parser.error("set the judge model with --model or JUDGE_MODEL")

    if args.dry_run:
        for iid in ids:
            record = json.loads((INPUTS / f"{iid}.json").read_text(encoding="utf-8"))
            prep = vo.spec_errors(record["specifications"])
            chars = len(SYSTEM) + len(render_input(record))
            print(f"{iid:28} ~{chars // 4} tokens  "
                  f"{'PREPARATION ERROR: ' + '; '.join(prep) if prep else 'spec ok'}")
        print("dry run: no model calls, nothing written")
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    not_valid = []
    for iid in ids:
        result = judge_and_decide(iid, args)
        (OUT / f"{iid}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
        repairs = "+".join(r["type"] for r in result["repairs"]) or "none"
        print(f"{iid:28} {result['verdict']:24} repairs: {repairs}", flush=True)
        if result["status"] != "valid":
            not_valid.append(iid)
            for e in result["validation_errors"][:5]:
                print(f"    - {e}", flush=True)
    print(f"wrote {len(ids)} file(s) -> {OUT}")
    if not_valid:
        print(f"!! not valid: {', '.join(not_valid)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
