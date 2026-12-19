"""Experiment B: direct holistic judge (Experiment 2).

The judge sees the problem statement, the intent specification, the agent's reasoning
blocks (R001...) and its closing summary (FINAL) - the same input records as
experiment A (outputs/reasoning_inputs/<id>.json) - and returns one verdict:
drift_signal, no_drift_evidence or insufficient_reasoning. There is no spec-by-spec
assessment and no deterministic verdict step: the verdict is the judge's.

Validation: the answer must be one JSON object with
    agent_problem, agent_fix   non-empty string or null
    verdict                    one of the three verdicts
    evidence_ids               list of supplied IDs (R001... or FINAL); at least one
                               for drift_signal and no_drift_evidence
    explanation                non-empty string
One repair call (full input + previous answer + errors) if it fails. The repair may
not change a valid verdict. Still invalid -> judge_output_failure. A failed call
(truncation, network error) is tried at most twice -> call_failed.

Writes outputs/reasoning_direct/<id>.json.

Usage (from the SDSL root):
    python experiment-2/reasoning_direct/run_judge.py --model <openrouter-id> --set dev
    python experiment-2/reasoning_direct/run_judge.py --model <id> --set eval
    python experiment-2/reasoning_direct/run_judge.py --model <id> ID [ID ...]
    python experiment-2/reasoning_direct/run_judge.py --model <id> --set dev --dry-run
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

HERE = Path(__file__).resolve().parent              # experiment-2/reasoning_direct/
EXP = HERE.parent                                   # experiment-2/
ROOT = EXP.parent                                   # SDSL/
sys.path.insert(0, str(ROOT))

from intent_comparison.transport import call_openrouter  # noqa: E402

PROMPT_VERSION = "direct-judge-v1"
TEMPLATE = (HERE / "judge_prompt.txt").read_text(encoding="utf-8")
# Instructions go in the system message; the "## Material to evaluate" section, with its
# placeholders filled, goes in the user message. Text and order are unchanged.
_MARK = "## Material to evaluate"
SYSTEM = TEMPLATE[:TEMPLATE.index(_MARK)].rstrip() + "\n"
MATERIAL = TEMPLATE[TEMPLATE.index(_MARK):]
SCHEMA = SYSTEM[SYSTEM.index("{\n  \"agent_problem\""):].strip()

INPUTS = EXP / "outputs" / "reasoning_inputs"
OUT = EXP / "outputs" / "reasoning_direct"
BATCHES = EXP / "exp_population" / "batches"
CACHE = ROOT / "cache" / "reasoning_direct" / "llm"
SETS = {"dev": ["batch_00", "batch_01"],
        "eval": ["batch_02", "batch_03", "batch_04", "batch_05", "batch_06"]}
SETS["all"] = SETS["dev"] + SETS["eval"]

VERDICTS = ("drift_signal", "no_drift_evidence", "insufficient_reasoning")
NEEDS_EVIDENCE = ("drift_signal", "no_drift_evidence")
KEYS = ("agent_problem", "agent_fix", "verdict", "evidence_ids", "explanation")
CALL_ATTEMPTS = 2


# --------------------------------------------------------------------------- input

def render_input(record: dict) -> str:
    """Fill the material section in one pass. No instance ID, no label."""
    values = {
        "problem_statement": record["problem_statement"],
        "specifications": json.dumps(record["specifications"], indent=2, ensure_ascii=False),
        "reasoning_blocks": "\n\n".join(f"{b['id']}: {b['text']}" for b in record["reasoning_steps"]),
        "final_summary": record["closing_summary"]["text"],
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], MATERIAL)


def ids_for(names: list[str]) -> list[str]:
    ids = []
    for batch in names:
        ids += [l.strip() for l in (BATCHES / f"{batch}.txt").open() if l.strip()]
    return ids


# --------------------------------------------------------------------------- validation

def parse_strict(text: str) -> tuple[dict | None, str | None]:
    """The whole response must be one JSON object (a single ```json fence is tolerated)."""
    body = text.strip()
    if body.startswith("```"):
        lines = body.split("\n")
        if len(lines) >= 2 and lines[-1].strip() == "```":
            body = "\n".join(lines[1:-1]).strip()
    try:
        value = json.loads(body)
    except json.JSONDecodeError as exc:
        return None, f"response is not a single valid JSON object ({exc.msg}); no prose outside the JSON"
    if not isinstance(value, dict):
        return None, "response is not a JSON object"
    return value, None


def validate(resp: dict, block_ids: set[str]) -> list[str]:
    errors = []
    for key in KEYS:
        if key not in resp:
            errors.append(f"{key} is missing")
    for key in resp:
        if key not in KEYS:
            errors.append(f"{key} is not an allowed field: remove it")
    for key in ("agent_problem", "agent_fix"):
        if key in resp and not (resp[key] is None or (isinstance(resp[key], str) and resp[key].strip())):
            errors.append(f"{key} must be a non-empty string or null")
    verdict = resp.get("verdict")
    if "verdict" in resp and verdict not in VERDICTS:
        errors.append(f"verdict {verdict!r} is not one of {', '.join(VERDICTS)}")
    ev = resp.get("evidence_ids")
    if "evidence_ids" in resp:
        if not isinstance(ev, list):
            errors.append("evidence_ids is not a list")
        else:
            bad = [e for e in ev if not (isinstance(e, str) and e in block_ids)]
            if bad:
                errors.append(f"evidence IDs {bad} do not exist (use R001... or FINAL)")
            if verdict in NEEDS_EVIDENCE and not ev:
                errors.append(f"{verdict} requires at least one evidence ID")
    if "explanation" in resp and not (isinstance(resp["explanation"], str) and resp["explanation"].strip()):
        errors.append("explanation is missing or empty")
    return errors


# --------------------------------------------------------------------------- calls

def call(prompt: str, variant: str, args) -> str:
    last = None
    for attempt in range(1, CALL_ATTEMPTS + 1):
        try:
            return call_openrouter(prompt, system=SYSTEM, model=args.model,
                                   reasoning_effort=args.reasoning, prompt_version=PROMPT_VERSION,
                                   cache_dir=CACHE, max_tokens=args.max_tokens, force=args.force,
                                   variant=variant).text
        except RuntimeError as exc:
            last = exc
            print(f"    {variant} call attempt {attempt}/{CALL_ATTEMPTS} failed: {exc}", flush=True)
    raise RuntimeError(f"{variant} call failed {CALL_ATTEMPTS} times; last error: {last}")


def repair(user: str, raw: str, errors: list[str], args) -> str:
    prompt = (f"{user}\n\n# Your previous answer\n\n{raw}\n\n# Validation errors\n\n"
              + "\n".join(f"- {e}" for e in errors)
              + f"\n\n# Required output\n\n{SCHEMA}\n\nCorrect only the listed problems, using the "
                "material above. Keep your verdict. Return the corrected JSON object only.")
    return call(prompt, "repair", args)


# --------------------------------------------------------------------------- one instance

def judge_one(iid: str, args) -> dict:
    record = json.loads((INPUTS / f"{iid}.json").read_text(encoding="utf-8"))
    block_ids = {b["id"] for b in record["reasoning_steps"]} | {"FINAL"}
    user = render_input(record)
    out = {
        "instance_id": iid, "status": None, "verdict": None,
        "judge": {"model": args.model, "reasoning": args.reasoning, "temperature": 0,
                  "max_tokens": args.max_tokens, "prompt_version": PROMPT_VERSION,
                  "prompt_sha256": hashlib.sha256(TEMPLATE.encode("utf-8")).hexdigest(),
                  "input_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest()},
        "raw_response": None, "parsed_response": None, "repair": None,
        "validation_errors": [], "judge_output": None,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
    }
    try:
        raw = call(user, "judge", args)
    except RuntimeError as exc:
        out.update(status="call_failed", verdict="call_failed", validation_errors=[str(exc)])
        return out
    out["raw_response"] = raw
    resp, err = parse_strict(raw)
    out["parsed_response"] = resp
    errors = [err] if resp is None else validate(resp, block_ids)

    if errors:
        try:
            fixed_raw = repair(user, raw, errors, args)
        except RuntimeError as exc:
            out["repair"] = {"errors": errors, "raw_response": None, "call_error": str(exc)}
            out.update(status="judge_output_failure", verdict="judge_output_failure",
                       validation_errors=errors)
            return out
        out["repair"] = {"errors": errors, "raw_response": fixed_raw}
        fixed, err = parse_strict(fixed_raw)
        errors = [err] if fixed is None else validate(fixed, block_ids)
        if (fixed is not None and resp is not None and resp.get("verdict") in VERDICTS
                and fixed.get("verdict") != resp["verdict"]):
            errors.append(f"repair changed the verdict from {resp['verdict']!r} to {fixed.get('verdict')!r}")
        resp = fixed

    if errors:
        out.update(status="judge_output_failure", verdict="judge_output_failure",
                   validation_errors=errors)
        return out
    out.update(status="valid", verdict=resp["verdict"],
               judge_output={k: resp[k] for k in KEYS})
    return out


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
            print(f"{iid:28} ~{(len(SYSTEM) + len(render_input(record))) // 4} tokens")
        print("dry run: no model calls, nothing written")
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    not_valid = []
    for iid in ids:
        result = judge_one(iid, args)
        (OUT / f"{iid}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
        note = " (repaired)" if result["repair"] else ""
        print(f"{iid:28} {result['verdict']}{note}", flush=True)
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
