"""Compare extracted patch intents against SWE-bench issue prose.

Examples:
    python -m intent_comparison.cli cache-issues django__django-14434
    python -m intent_comparison.cli prompt django__django-14434 \
        --model z-ai/glm-5.3 --reasoning high
    python -m intent_comparison.cli compare django__django-14434 \
        --model z-ai/glm-5.3 --reasoning high
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import re
import sys
from pathlib import Path

from .issues import IssueNotFound, cache_from_hub, load_issue
from .prompt import PROMPT_VERSION, SYSTEM, build_prompt
from .repair import (
    REPAIR_SYSTEM, REPAIR_VERSION, apply_repairs, build_repair_prompt,
    input_hashes, quote_errors,
)
from .transport import call_openrouter, extract_json


ALIGNMENTS = {"aligned", "partially_aligned", "not_aligned", "uncertain"}
ANONYMOUS_VERDICTS = {
    "both_aligned",
    "a_more_aligned",
    "b_more_aligned",
    "neither_aligned",
    "uncertain",
}
CONFIDENCES = {"high", "medium", "low"}
CHANGE_ANSWERS = {"yes", "no", "unknown"}


def classify_change(item: dict) -> str:
    """The behavior-change rule, applied in code rather than by the judge."""
    if item["needed_for_reported_case"] or item["changes_previous_behavior"] == "no":
        return "not_counted"
    if item["changes_previous_behavior"] == "unknown":
        return "verification_gap"
    return "failure"


def behavior_change_audit(result: dict, intents: dict[str, str]) -> dict:
    """Apply the rule to the judge's per-change answers and flag disagreements.

    The judge answers two factual questions per change; whether a change is a
    failure follows mechanically.  This records that classification and any
    place where the judge's own rating contradicts it, so inconsistent
    judging is visible instead of silent.  It does not change the verdict.
    """
    audit = {"rule": "failure = not needed for reported case AND changes previous behavior",
             "arms": {}, "flags": []}
    failures = {}
    for label in ("a", "b"):
        arm = result[f"arm_{label}"]
        rows = []
        for item in arm["behavior_changes"]:
            rows.append({**item, "counted_as": classify_change(item),
                         "excerpt_grounded": _is_grounded_excerpt(
                             item["intent_excerpt"], intents[label])})
        failures[label] = sum(row["counted_as"] == "failure" for row in rows)
        audit["arms"][label] = {"changes": rows, "failures": failures[label]}
        if failures[label] and arm["alignment"] == "aligned":
            audit["flags"].append(
                f"arm_{label} rated aligned despite {failures[label]} counted failure(s)")
        if any(not row["excerpt_grounded"] for row in rows):
            audit["flags"].append(f"arm_{label} has behavior_changes excerpts not found in its intent")
    verdict = result["relative_verdict"]
    favoured = {"a_more_aligned": "a", "b_more_aligned": "b"}.get(verdict)
    if failures["a"] != failures["b"]:
        fewer = "a" if failures["a"] < failures["b"] else "b"
        if verdict == "both_aligned" and min(failures.values()) == 0:
            audit["flags"].append(
                f"both_aligned although only arm_{'b' if fewer == 'a' else 'a'} has counted failures")
        if favoured and favoured != fewer and failures[favoured] and not failures[fewer]:
            audit["flags"].append(
                f"verdict favours arm_{favoured}, the only arm with counted failures")
    return audit


def _slug(value: str) -> str:
    return value.replace("/", "_").replace(":", "_")


def _intent_path(
    outputs: Path,
    instance_id: str,
    label: str,
    model: str,
    reasoning: str | None,
    run: int,
) -> Path:
    slug = _slug(model) + (f"_{reasoning}" if reasoning else "")
    directory = outputs / "packs" / instance_id
    base = directory / f"intent_{label.lower()}_{slug}.json"
    if run == 1 and base.exists():
        return base
    path = directory / f"intent_{label.lower()}_{slug}_run{run}.json"
    if not path.exists():
        raise FileNotFoundError(f"intent output not found: {path}")
    return path


def _load_intent(path: Path, instance_id: str, label: str) -> dict:
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("instance_id") != instance_id:
        raise ValueError(f"{path} belongs to {record.get('instance_id')!r}")
    if record.get("anonymous_patch") != label:
        raise ValueError(f"{path} is arm {record.get('anonymous_patch')!r}, expected {label}")
    if not isinstance(record.get("intent"), str) or not record["intent"].strip():
        raise ValueError(f"{path} has no non-empty intent")
    return record


def _load_inputs(args, instance_id: str) -> tuple[dict, dict, dict]:
    intent_model = args.intent_model or args.model
    intent_reasoning = (
        args.intent_reasoning if args.intent_reasoning is not None else args.reasoning
    )
    a = _load_intent(
        _intent_path(
            args.outputs, instance_id, "A", intent_model, intent_reasoning,
            args.intent_run,
        ),
        instance_id,
        "A",
    )
    b = _load_intent(
        _intent_path(
            args.outputs, instance_id, "B", intent_model, intent_reasoning,
            args.intent_run,
        ),
        instance_id,
        "B",
    )
    issue = load_issue(instance_id, args.issues, require_hints=args.include_hints)
    # Validation and repair must see exactly the context supplied to the model.
    if not args.include_hints:
        issue = {**issue, "hints_text": ""}
    return issue, a, b


def _build_for_instance(args, instance_id: str) -> tuple[str, dict, dict, dict]:
    issue, a, b = _load_inputs(args, instance_id)
    hints = issue["hints_text"] if args.include_hints else ""
    prompt = build_prompt(issue["problem_statement"], hints, a["intent"], b["intent"])
    return prompt, issue, a, b


def _validate_anonymous(result: dict) -> None:
    for arm in ("arm_a", "arm_b"):
        value = result.get(arm)
        if not isinstance(value, dict):
            raise ValueError(f"model output is missing object {arm}")
        if value.get("alignment") not in ALIGNMENTS:
            raise ValueError(f"invalid {arm}.alignment: {value.get('alignment')!r}")
        changes = value.get("behavior_changes", [])
        if not isinstance(changes, list):
            raise ValueError(f"{arm}.behavior_changes must be a list (may be empty)")
        for item in changes:
            if not (isinstance(item, dict)
                    and isinstance(item.get("change"), str)
                    and isinstance(item.get("intent_excerpt"), str)
                    and isinstance(item.get("needed_for_reported_case"), bool)
                    and item.get("changes_previous_behavior") in CHANGE_ANSWERS):
                raise ValueError(f"invalid behavior_changes item in {arm}: {item!r}")
        evidence = value.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError(f"{arm}.evidence must be a non-empty list")
        for item in evidence:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str)
                for key in ("issue_excerpt", "intent_excerpt", "explanation")
            ):
                raise ValueError(f"invalid evidence item in {arm}")
    if result.get("relative_verdict") not in ANONYMOUS_VERDICTS:
        raise ValueError(f"invalid relative_verdict: {result.get('relative_verdict')!r}")
    if result.get("confidence") not in CONFIDENCES:
        raise ValueError(f"invalid confidence: {result.get('confidence')!r}")
    if not isinstance(result.get("reason"), str):
        raise ValueError("reason must be a string")
    hints_effect = result.get("hints_effect")
    if not isinstance(hints_effect, dict):
        raise ValueError("hints_effect must be an object")
    if not isinstance(hints_effect.get("used"), bool):
        raise ValueError("hints_effect.used must be boolean")
    if not isinstance(hints_effect.get("changed_verdict"), bool):
        raise ValueError("hints_effect.changed_verdict must be boolean")
    for field in ("hint_excerpt", "summary"):
        if not isinstance(hints_effect.get(field), str):
            raise ValueError(f"hints_effect.{field} must be a string")


def _normalise_anonymous_schema(result: dict) -> dict:
    """Repair narrow, unambiguous JSON-key slips without changing a judgment."""
    for arm in ("arm_a", "arm_b"):
        value = result.get(arm)
        if not isinstance(value, dict):
            continue
        evidence = value.get("evidence")
        if not isinstance(evidence, list):
            continue
        for item in evidence:
            if not isinstance(item, dict) or "explanation" in item:
                continue
            for alias in ("planation", "explaination"):
                if isinstance(item.get(alias), str):
                    item["explanation"] = item.pop(alias)
                    break
    return result


_EVIDENCE_ID = re.compile(
    r"\s*,?\s*(?:AF|BR|CL|CO|DEF|DF|DOC|PS|RD|SR|WR)-[0-9a-f]{10}\b"
)
_ELLIPSIS = re.compile(r"(?:\.\.\.|…)")
_LONG_HEX = re.compile(r"\b[0-9a-f]{12,64}\b", re.IGNORECASE)


def _normalise_excerpt(text: str) -> str:
    """Remove audit IDs and normalize layout without changing semantic words."""
    cleaned_lines = []
    # Markdown code ticks are presentation, not content. Models often quote
    # the exact words of an intent while omitting ticks around identifiers.
    text = text.replace("`", "").replace("\u200b", "").replace("\ufeff", "")
    text = _LONG_HEX.sub("<hash>", _EVIDENCE_ID.sub("", text))
    for line in text.splitlines():
        # Issue reports often quote tracebacks with a line number on every
        # physical line and repeat the Python comment marker on continuations.
        line = re.sub(r"^\s*(?:->\s*)?\d+\s+", "", line)
        line = re.sub(r"^\s*#\s?", "", line)
        cleaned_lines.append(line)
    return " ".join(" ".join(cleaned_lines).split())


def _is_grounded_excerpt(excerpt: str, source: str) -> bool:
    """Accept exact quotes and controlled omissions, never free paraphrases."""
    if not excerpt:
        return False
    if excerpt in source:
        return True
    normal_source = _normalise_excerpt(source)
    normal_excerpt = _normalise_excerpt(excerpt)
    if not normal_excerpt:
        return False
    if normal_excerpt in normal_source:
        return True
    folded_source = normal_source.casefold()
    folded_excerpt = normal_excerpt.casefold()
    if folded_excerpt in folded_source:
        return True

    # Models sometimes use an explicit ellipsis to omit an evidence ID or a
    # clause. Require every remaining fragment to occur in source order.
    fragments = [part.strip() for part in _ELLIPSIS.split(folded_excerpt) if part.strip()]
    if len(fragments) < 2 or any(len(fragment) < 8 for fragment in fragments):
        return False
    cursor = 0
    for fragment in fragments:
        position = folded_source.find(fragment, cursor)
        if position < 0:
            return False
        cursor = position + len(fragment)
    return True


def _validate_grounding(result: dict, issue: dict, a: dict, b: dict) -> None:
    """Require every claimed excerpt to be traceable to its named source."""
    for label, intent in (("a", a["intent"]), ("b", b["intent"])):
        for index, evidence in enumerate(result[f"arm_{label}"]["evidence"], 1):
            issue_excerpt = evidence["issue_excerpt"]
            intent_excerpt = evidence["intent_excerpt"]
            if not _is_grounded_excerpt(issue_excerpt, issue["problem_statement"]):
                raise ValueError(
                    f"arm_{label}.evidence[{index}] issue_excerpt is not grounded "
                    "in the problem statement"
                )
            if not _is_grounded_excerpt(intent_excerpt, intent):
                raise ValueError(
                    f"arm_{label}.evidence[{index}] intent_excerpt is not grounded "
                    f"in intent {label.upper()}"
                )

    hints_effect = result["hints_effect"]
    hint_excerpt = hints_effect["hint_excerpt"]
    if hints_effect["used"]:
        if not _is_grounded_excerpt(hint_excerpt, issue["hints_text"]):
            raise ValueError(
                "hints_effect.hint_excerpt is not grounded in hints_text"
            )
    elif hint_excerpt:
        raise ValueError("hints_effect.hint_excerpt must be empty when hints were unused")


def _load_key(outputs: Path, instance_id: str) -> dict:
    path = outputs / "packs" / instance_id / "key.json"
    key = json.loads(path.read_text(encoding="utf-8"))
    if {key.get("A"), key.get("B")} != {"gold", "candidate"}:
        raise ValueError(f"invalid anonymous-arm key: {path}")
    return key


def translate_result(result: dict, key: dict) -> dict:
    """Reveal roles only after the anonymous judgment has been produced."""
    role_to_arm = {role: label for label, role in (("A", key["A"]), ("B", key["B"]))}
    anonymous_verdict = result["relative_verdict"]
    if anonymous_verdict == "a_more_aligned":
        verdict = f"{key['A']}_more_aligned"
    elif anonymous_verdict == "b_more_aligned":
        verdict = f"{key['B']}_more_aligned"
    else:
        verdict = anonymous_verdict

    translated = {
        "verdict": verdict,
        "gold": {
            "anonymous_arm": role_to_arm["gold"],
            **result[f"arm_{role_to_arm['gold'].lower()}"],
        },
        "candidate": {
            "anonymous_arm": role_to_arm["candidate"],
            **result[f"arm_{role_to_arm['candidate'].lower()}"],
        },
        "reason": result["reason"],
        "hints_effect": result["hints_effect"],
        "confidence": result["confidence"],
    }
    return translated


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _alignment_path(args, instance_id: str, attempt: int = 1) -> Path:
    out_dir = args.outputs / "intent_comparison" / instance_id
    suffix = f"_run{attempt}" if getattr(args, "repeat", 1) > 1 else ""
    slug = _slug(args.model) + (f"_{args.reasoning}" if args.reasoning else "")
    context = "with_hints" if args.include_hints else "problem_only"
    return out_dir / f"alignment_{slug}_{context}{suffix}.json"


def _retire_existing_alignment(args, instance_id: str, attempt: int = 1) -> Path | None:
    """Move a result aside before a forced rerun so tables cannot show it as fresh."""
    path = _alignment_path(args, instance_id, attempt)
    if not path.exists():
        return None
    retired_dir = path.parent / "superseded"
    retired_dir.mkdir(parents=True, exist_ok=True)
    stamp = path.stat().st_mtime_ns
    retired = retired_dir / f"{path.stem}_{stamp}{path.suffix}"
    counter = 1
    while retired.exists():
        retired = retired_dir / f"{path.stem}_{stamp}_{counter}{path.suffix}"
        counter += 1
    path.replace(retired)
    return retired


def _write_alignment(
    args,
    instance_id: str,
    anonymous: dict,
    issue: dict,
    a: dict,
    b: dict,
    *,
    attempt: int = 1,
    source_path: Path | None = None,
    audit: dict | None = None,
    prompt_version: str = PROMPT_VERSION,
) -> tuple[Path, dict]:
    """Translate and save one already-validated anonymous judgment."""
    translated = translate_result(anonymous, _load_key(args.outputs, instance_id))
    path = _alignment_path(args, instance_id, attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "instance_id": instance_id,
        "model": args.model,
        "provider": "openrouter",
        "reasoning_effort": args.reasoning,
        "prompt_version": prompt_version,
        "run": attempt,
        "inputs": {
            "problem_statement_sha256": _digest(issue["problem_statement"]),
            "hints_text_sha256": _digest(
                issue["hints_text"] if args.include_hints else ""
            ),
            "intent_a_sha256": _digest(a["intent"]),
            "intent_b_sha256": _digest(b["intent"]),
            "hints_included": args.include_hints,
        },
        "anonymous_judgment": anonymous,
        "comparison": translated,
    }
    if source_path is not None:
        record["result_source"] = {
            "kind": "reviewed_saved_judgment",
            "path": str(source_path),
            "sha256": _digest(source_path.read_text(encoding="utf-8")),
        }
    if audit is not None:
        record["quotation_repair"] = audit
    if all("behavior_changes" in anonymous.get(f"arm_{x}", {}) for x in ("a", "b")):
        record["behavior_change_audit"] = behavior_change_audit(
            anonymous, {"a": a["intent"], "b": b["intent"]})
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return path, translated


def cmd_cache_issues(args) -> int:
    count = cache_from_hub(args.issues, args.instance_id or None)
    print(f"cached {count} issue row(s) at {args.issues}")
    return 0


def cmd_prompt(args) -> int:
    prompt, _, _, _ = _build_for_instance(args, args.instance_id[0])
    print(prompt)
    return 0


def cmd_compare(args) -> int:
    failed = False
    for instance_id in args.instance_id:
        prompt, issue, a, b = _build_for_instance(args, instance_id)
        for attempt in range(1, args.repeat + 1):
            variant = f"run{attempt}" if args.repeat > 1 else None
            # Cached invalid responses are new attempts too. Never leave a stale
            # success active while a rerun fails validation.
            _retire_existing_alignment(args, instance_id, attempt)
            try:
                response = call_openrouter(
                    prompt,
                    system=SYSTEM,
                    model=args.model,
                    reasoning_effort=args.reasoning,
                    prompt_version=PROMPT_VERSION,
                    cache_dir=args.cache,
                    max_tokens=args.max_tokens,
                    force=args.force,
                    variant=variant,
                )
            except RuntimeError as exc:
                print(f"{instance_id}: {exc}", file=sys.stderr)
                failed = True
                continue
            anonymous = extract_json(response.text)
            out_dir = args.outputs / "intent_comparison" / instance_id
            out_dir.mkdir(parents=True, exist_ok=True)
            suffix = f"_run{attempt}" if args.repeat > 1 else ""
            slug = _slug(args.model) + (f"_{args.reasoning}" if args.reasoning else "")
            context = "with_hints" if args.include_hints else "problem_only"
            if anonymous is None:
                raw = out_dir / f"unparsed_{slug}_{context}{suffix}.txt"
                raw.write_text(response.text, encoding="utf-8")
                print(f"{instance_id}: no JSON found -> {raw}", file=sys.stderr)
                failed = True
                continue
            original = deepcopy(anonymous)
            anonymous = _normalise_anonymous_schema(anonymous)
            audit = None
            try:
                _validate_anonymous(anonymous)
                errors = quote_errors(anonymous, issue, a, b, _is_grounded_excerpt)
                if errors and not args.no_quote_repair:
                    raw = out_dir / f"invalid_{slug}_{context}{suffix}.json"
                    raw.write_text(json.dumps(original, indent=2), encoding="utf-8")
                    print(
                        f"{instance_id}: repairing {len(errors)} quotation(s) "
                        "with one additional model call", flush=True,
                    )
                    repair_response = call_openrouter(
                        build_repair_prompt(errors), system=REPAIR_SYSTEM,
                        model=args.model, reasoning_effort=args.reasoning,
                        prompt_version=REPAIR_VERSION, cache_dir=args.cache,
                        max_tokens=args.max_tokens, force=args.force,
                        variant=variant,
                    )
                    repair_path = out_dir / f"quote_repair_{slug}_{context}{suffix}.txt"
                    repair_path.write_text(repair_response.text, encoding="utf-8")
                    anonymous, changes = apply_repairs(
                        anonymous, errors, extract_json(repair_response.text),
                    )
                    audit = {
                        "method": "model_quote_repair",
                        "version": REPAIR_VERSION,
                        "original_anonymous_judgment": original,
                        "original_response_sha256": _digest(response.text),
                        "changes": changes,
                        "repair_response_sha256": _digest(repair_response.text),
                        "repair_cached": repair_response.cached,
                    }
                _validate_grounding(anonymous, issue, a, b)
            except (RuntimeError, ValueError) as exc:
                raw = out_dir / f"invalid_{slug}_{context}{suffix}.json"
                raw.write_text(json.dumps(original, indent=2), encoding="utf-8")
                print(f"{instance_id}: {exc} -> {raw}", file=sys.stderr)
                failed = True
                continue

            # The model never sees this mapping. Reveal it only after validating
            # and recording the anonymous judgment in memory.
            path, translated = _write_alignment(
                args, instance_id, anonymous, issue, a, b, attempt=attempt, audit=audit,
            )
            tag = "cached" if response.cached else f"{response.seconds:.1f}s"
            print(
                f"{instance_id}: {translated['verdict']} "
                f"(confidence {translated['confidence']}, {tag}) -> {path}"
            )
            saved = json.loads(path.read_text(encoding="utf-8"))
            for flag in saved.get("behavior_change_audit", {}).get("flags", []):
                print(f"{instance_id}:   RULE CHECK: {flag}")
    return 1 if failed else 0


def cmd_validate_saved(args) -> int:
    """Validate and promote a reviewed anonymous judgment without an API call."""
    _, issue, a, b = _build_for_instance(args, args.instance_id)
    original_text = args.result.read_text(encoding="utf-8")
    anonymous = json.loads(original_text)
    if not isinstance(anonymous, dict):
        raise ValueError(f"expected a JSON object in {args.result}")
    original = deepcopy(anonymous)
    anonymous = _normalise_anonymous_schema(anonymous)
    _validate_anonymous(anonymous)
    audit = None
    source_version = args.source_prompt_version
    if args.repairs:
        review = json.loads(args.repairs.read_text(encoding="utf-8"))
        if review.get("response_sha256") != _digest(original_text):
            raise ValueError("reviewed repairs belong to a different model response")
        if review.get("inputs") != input_hashes(issue, a, b):
            raise ValueError("reviewed repairs belong to different issue or intent inputs")
        if review.get("prompt_version") != source_version:
            raise ValueError("reviewed repairs disagree with --source-prompt-version")
        errors = quote_errors(anonymous, issue, a, b, _is_grounded_excerpt)
        anonymous, changes = apply_repairs(
            anonymous, errors, {"replacements": review.get("replacements")},
        )
        audit = {
            "method": "reviewed_quote_repair", "version": REPAIR_VERSION,
            "original_anonymous_judgment": original,
            "original_response_sha256": _digest(original_text),
            "changes": changes, "review_file": str(args.repairs),
            "review_sha256": _digest(args.repairs.read_text(encoding="utf-8")),
        }
    _validate_grounding(anonymous, issue, a, b)
    path, translated = _write_alignment(
        args,
        args.instance_id,
        anonymous,
        issue,
        a,
        b,
        source_path=args.result,
        audit=audit,
        prompt_version=source_version,
    )
    print(
        f"{args.instance_id}: {translated['verdict']} "
        f"(confidence {translated['confidence']}, reviewed saved result) -> {path}"
    )
    return 0


def cmd_table(args) -> int:
    rows = []
    missing = []
    for instance_id in args.instance_id:
        directory = args.outputs / "intent_comparison" / instance_id
        paths = sorted(directory.glob("alignment_*.json"))
        if not paths:
            missing.append(instance_id)
        for path in paths:
            record = json.loads(path.read_text(encoding="utf-8"))
            comparison = record["comparison"]
            rows.append(
                (
                    instance_id,
                    record["model"],
                    record.get("reasoning_effort") or "-",
                    comparison["verdict"],
                    comparison["gold"]["alignment"],
                    comparison["candidate"]["alignment"],
                    comparison["confidence"],
                )
            )
    if not rows:
        print("no comparison results found", file=sys.stderr)
        return 1
    print("instance\tmodel\teffort\tverdict\tgold\tcandidate\tconfidence")
    for row in rows:
        print("\t".join(row))
    if missing:
        print("missing validated comparisons: " + ", ".join(missing), file=sys.stderr)
    return 1 if missing else 0


def _add_shared_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument(
        "--issues",
        type=Path,
        default=Path("cache/intent_comparison/swe_bench_verified_issues.jsonl"),
    )
    parser.add_argument("--model", default="z-ai/glm-5.3")
    parser.add_argument("--reasoning", default="high")
    parser.add_argument("--intent-model")
    parser.add_argument("--intent-reasoning")
    parser.add_argument("--intent-run", type=int, default=1)
    hints = parser.add_mutually_exclusive_group()
    hints.add_argument("--include-hints", action="store_true")
    hints.add_argument("--no-hints", action="store_false", dest="include_hints")
    parser.set_defaults(include_hints=False)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="intent-comparison", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    cache = sub.add_parser("cache-issues", help="cache issue statements and hints")
    cache.add_argument("instance_id", nargs="*")
    cache.add_argument(
        "--issues",
        type=Path,
        default=Path("cache/intent_comparison/swe_bench_verified_issues.jsonl"),
    )
    cache.set_defaults(func=cmd_cache_issues)

    prompt = sub.add_parser("prompt", help="print one complete anonymous prompt")
    prompt.add_argument("instance_id", nargs=1)
    _add_shared_options(prompt)
    prompt.set_defaults(func=cmd_prompt)

    compare = sub.add_parser("compare", help="compare extracted intents with issues")
    compare.add_argument("instance_id", nargs="+")
    _add_shared_options(compare)
    compare.add_argument("--provider", choices=["openrouter"], default="openrouter")
    compare.add_argument("--repeat", type=int, default=1)
    compare.add_argument(
        "--max-tokens",
        type=int,
        default=65536,
        help="completion budget including reasoning tokens (default: 65536)",
    )
    compare.add_argument("--force", action="store_true")
    compare.add_argument(
        "--no-quote-repair", action="store_true",
        help="disable the single extra call used to repair invalid quotations",
    )
    compare.add_argument("--cache", type=Path, default=Path("cache/intent_comparison/llm"))
    compare.set_defaults(func=cmd_compare)

    validate = sub.add_parser(
        "validate-saved",
        help="validate and promote a reviewed anonymous judgment without an API call",
    )
    validate.add_argument("instance_id")
    validate.add_argument("result", type=Path)
    validate.add_argument("--repairs", type=Path, help="reviewed quotation-replacement JSON")
    validate.add_argument(
        "--source-prompt-version", required=True,
        help="prompt version that produced the saved response (e.g. issue-intent-alignment-v3)",
    )
    _add_shared_options(validate)
    validate.set_defaults(func=cmd_validate_saved)

    table = sub.add_parser("table", help="print a TSV summary of saved comparisons")
    table.add_argument("instance_id", nargs="+")
    table.add_argument("--outputs", type=Path, default=Path("outputs"))
    table.set_defaults(func=cmd_table)

    args = parser.parse_args(argv)
    if getattr(args, "repeat", 1) < 1:
        parser.error("--repeat must be at least 1")
    if getattr(args, "intent_run", 1) < 1:
        parser.error("--intent-run must be at least 1")
    try:
        return args.func(args)
    except (FileNotFoundError, IssueNotFound, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
