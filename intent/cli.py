"""Command line for the intent layer.

    python -m intent.cli pack   django__django-14434
    python -m intent.cli extract django__django-14434 --provider openrouter
    python -m intent.cli intent-prompt django__django-14434 A
    python -m intent.cli prompt django__django-14434
    python -m intent.cli run    django__django-14434
    python -m intent.cli run    django__django-14434 --model openai/gpt-5.6-terra
    python -m intent.cli run    django__django-14434 --reasoning high
    python -m intent.cli run    django__django-14434 --repeat 3
    python -m intent.cli table  django__django-14434 pydata__xarray-6461
    python -m intent.cli key    django__django-14434

`pack` writes two anonymised packs and a key.
`prompt` prints the full prompt, for pasting into a chat interface.
`run` calls the model and saves the response.
`key` reveals which pack was which -- read it only after recording a verdict.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from .llm import call, choose_provider, extract_json
from .pack import PackError, Sources, build_pair, write_pair
from .prompt import (
    INTENT_PROMPT_VERSION,
    INTENT_SYSTEM,
    PROMPT_VERSION,
    build_intent_prompt,
    build_prompt,
)


def load_packs(instance_id: str, outputs: Path) -> tuple[dict, dict]:
    directory = Path(outputs) / "packs" / instance_id
    a, b = directory / "pack_a.json", directory / "pack_b.json"
    if not (a.exists() and b.exists()):
        raise SystemExit(f"run: python -m intent.cli pack {instance_id}")
    return (json.loads(a.read_text(encoding="utf-8")),
            json.loads(b.read_text(encoding="utf-8")))


def cmd_pack(args) -> int:
    for instance_id in args.instance_id:
        try:
            out = write_pair(instance_id, args.outputs, args.work)
        except PackError as exc:
            print(f"{instance_id}: {exc}", file=sys.stderr)
            return 1
        a, b = load_packs(instance_id, args.outputs)
        print(f"== {instance_id}")
        for label, pack in (("A", a), ("B", b)):
            scope = pack["scope"]
            print(f"   pack {label}: {scope['symbols_changed']} symbol(s), "
                  f"+{scope['branches_added']}/-{scope['branches_removed']} branches, "
                  f"{len(pack['stated_reasoning'])} stated reasoning, "
                  f"{len(pack['file_changes'])} file change(s)")
            for entry in pack["source_changes"]:
                before_lines = sum(
                    item["source"].count("\n") + 1
                    for item in entry["before_definitions"]
                )
                after_lines = sum(
                    item["source"].count("\n") + 1
                    for item in entry["after_definitions"]
                )
                print(f"       {entry['subject']}  "
                      f"({before_lines} base -> {after_lines} after lines)")
        print(f"   -> {out}   (key.json written; do not read it yet)")
    return 0


def cmd_prompt(args) -> int:
    a, b = load_packs(args.instance_id[0], args.outputs)
    print(build_prompt(a, b, mode=args.mode))
    return 0


def cmd_intent_prompt(args) -> int:
    packs = dict(zip(("A", "B"), load_packs(args.instance_id, args.outputs)))
    print(build_intent_prompt(packs[args.label]))
    return 0


def _slug(model: str, reasoning: str | None) -> str:
    value = model.replace("/", "_").replace(":", "_")
    return value + (f"_{reasoning}" if reasoning else "")


def cmd_extract_intent(args) -> int:
    """Extract A and B independently; no request sees the other arm."""
    for instance_id in args.instance_id:
        pack_a, pack_b = load_packs(instance_id, args.outputs)
        out = Path(args.outputs) / "packs" / instance_id
        slug = _slug(args.model, args.reasoning)
        print(f"== {instance_id}  ({args.model} via "
              f"{choose_provider(args.model, args.provider)}, "
              f"prompt {INTENT_PROMPT_VERSION})")

        for label, pack in (("A", pack_a), ("B", pack_b)):
            prompt = build_intent_prompt(pack)
            pack_hash = hashlib.sha256(
                json.dumps(pack, sort_keys=True).encode("utf-8")
            ).hexdigest()
            for attempt in range(1, args.repeat + 1):
                variant = f"run{attempt}" if args.repeat > 1 else None
                response = call(
                    prompt,
                    model=args.model,
                    max_tokens=args.max_tokens,
                    force=args.force,
                    provider=args.provider,
                    reasoning_effort=args.reasoning,
                    prompt_version=INTENT_PROMPT_VERSION,
                    system=INTENT_SYSTEM,
                    cache_variant=variant,
                )
                parsed = extract_json(response.text)
                intent = parsed.get("intent") if isinstance(parsed, dict) else None
                suffix = f"_run{attempt}" if args.repeat > 1 else ""
                if not isinstance(intent, str) or not intent.strip():
                    raw = out / f"unparsed_intent_{label.lower()}_{slug}{suffix}.txt"
                    raw.write_text(response.text, encoding="utf-8")
                    print(f"   patch {label} run {attempt}: no non-empty intent field "
                          f"-> {raw}", file=sys.stderr)
                    continue

                record = {
                    "instance_id": instance_id,
                    "anonymous_patch": label,
                    "model": args.model,
                    "provider": choose_provider(args.model, args.provider),
                    "reasoning_effort": args.reasoning,
                    "prompt_version": INTENT_PROMPT_VERSION,
                    "pack_sha256": pack_hash,
                    "run": attempt,
                    "intent": intent.strip(),
                }
                path = out / f"intent_{label.lower()}_{slug}{suffix}.json"
                path.write_text(json.dumps(record, indent=2), encoding="utf-8")
                tag = "cached" if response.cached else f"{response.seconds:.1f}s"
                print(f"   patch {label} run {attempt}: {len(intent)} characters "
                      f"({tag}) -> {path}")
    return 0


def cmd_run(args) -> int:
    for instance_id in args.instance_id:
        a, b = load_packs(instance_id, args.outputs)
        prompt = build_prompt(a, b, mode=args.mode)
        out = Path(args.outputs) / "packs" / instance_id
        slug = args.model.replace("/", "_").replace(":", "_")
        if args.reasoning:
            slug += f"_{args.reasoning}"
        print(f"== {instance_id}  ({args.model} via "
              f"{choose_provider(args.model, args.provider)}, "
              f"prompt {PROMPT_VERSION}"
              f"{', reasoning=' + args.reasoning if args.reasoning else ''})")

        verdicts = []
        for attempt in range(1, args.repeat + 1):
            response = call(
                prompt, model=args.model, max_tokens=args.max_tokens,
                force=args.force, provider=args.provider,
                reasoning_effort=args.reasoning,
                cache_variant=f"run{attempt}" if args.repeat > 1 else None,
            )
            suffix = "" if args.repeat == 1 else f"_run{attempt}"
            tag = "cached" if response.cached else f"{response.seconds:.1f}s"

            verdict = extract_json(response.text)
            if verdict is None:
                # Keep the raw text so a parse failure is diagnosable rather
                # than silently lost.
                raw = out / f"unparsed_{slug}{suffix}.txt"
                raw.write_text(response.text, encoding="utf-8")
                print(f"   run {attempt}: NO JSON FOUND ({tag}) -> {raw}",
                      file=sys.stderr)
                continue

            record = {
                "instance_id": instance_id,
                "model": args.model,
                "provider": choose_provider(args.model, args.provider),
                "reasoning_effort": args.reasoning,
                "prompt_version": PROMPT_VERSION,
                "prompt_mode": args.mode,
                "run": attempt,
                "verdict": verdict,
            }
            if args.mode != "json":
                record["prose"] = response.text
            path = out / f"result_{slug}{suffix}.json"
            path.write_text(json.dumps(record, indent=2), encoding="utf-8")
            verdicts.append(verdict)

            grounded = [d for d in verdict.get("divergent_paths", [])
                        if d.get("grounded_in_packs")]
            print(f"   run {attempt}: {verdict.get('verdict', '?')} "
                  f"(confidence {verdict.get('confidence', '?')}) ({tag}) -> {path}")
            print(f"       same_rule={verdict.get('same_rule')}  "
                  f"paths={len(verdict.get('divergent_paths', []))} "
                  f"({len(grounded)} grounded)  "
                  f"contradictions={len(verdict.get('contradictions', []))}  "
                  f"beyond_packs={len(verdict.get('reasoning_beyond_packs', []))}")

        if len(verdicts) > 1:
            labels = {v.get("verdict") for v in verdicts}
            stable = len(labels) == 1
            print(f"   {len(verdicts)} runs: verdict "
                  f"{'stable' if stable else 'UNSTABLE ' + str(sorted(labels))}"
                  f"{'' if stable else '  <- the schema is underspecified'}")
    return 0


def cmd_table(args) -> int:
    """One row per result file. This is what goes in the scoring table."""
    rows = []
    for instance_id in args.instance_id:
        directory = Path(args.outputs) / "packs" / instance_id
        for path in sorted(directory.glob("result_*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            v = record["verdict"]
            paths = v.get("divergent_paths", [])
            rows.append({
                "instance": instance_id,
                "model": record["model"],
                "effort": record.get("reasoning_effort") or "-",
                "verdict": v.get("verdict", "?"),
                "same_rule": v.get("same_rule"),
                "paths": len(paths),
                "grounded": sum(1 for p in paths if p.get("grounded_in_packs")),
                "contradictions": len(v.get("contradictions", [])),
                "beyond": len(v.get("reasoning_beyond_packs", [])),
            })
    if not rows:
        print("no results yet", file=sys.stderr)
        return 1
    header = ["instance", "model", "effort", "verdict", "same_rule",
              "paths", "grounded", "contradictions", "beyond"]
    print("\t".join(header))
    for row in rows:
        print("\t".join(str(row[h]) for h in header))
    return 0


def cmd_key(args) -> int:
    for instance_id in args.instance_id:
        path = Path(args.outputs) / "packs" / instance_id / "key.json"
        if not path.exists():
            print(f"{instance_id}: no key", file=sys.stderr)
            continue
        key = json.loads(path.read_text(encoding="utf-8"))
        print(f"{instance_id}:  A = {key['A']}   B = {key['B']}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="intent", description=__doc__)
    parser.add_argument("--outputs", default="outputs", type=Path)
    parser.add_argument("--work", default="work", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("pack", help="build anonymised packs for both arms")
    p.add_argument("instance_id", nargs="+")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("prompt", help="print the prompt for manual pasting")
    p.add_argument("instance_id", nargs=1)
    p.add_argument("--mode", choices=["json", "prose", "both"], default="json")
    p.set_defaults(func=cmd_prompt)

    p = sub.add_parser(
        "intent-prompt", help="print one arm's independent intent prompt"
    )
    p.add_argument("instance_id")
    p.add_argument("label", choices=["A", "B"])
    p.set_defaults(func=cmd_intent_prompt)

    p = sub.add_parser(
        "extract", help="extract a detailed intent string from each arm independently"
    )
    p.add_argument("instance_id", nargs="+")
    p.add_argument("--model", default="anthropic/claude-sonnet-4.5")
    p.add_argument("--provider", choices=["openrouter", "anthropic", "openai"])
    p.add_argument("--repeat", type=int, default=1,
                   help="make and cache independent requests for stability checking")
    p.add_argument("--max-tokens", type=int, default=8000)
    p.add_argument("--reasoning", choices=["none", "low", "medium", "high", "max"])
    p.add_argument("--force", action="store_true", help="ignore cached responses")
    p.set_defaults(func=cmd_extract_intent)

    p = sub.add_parser("run", help="call the model")
    p.add_argument("instance_id", nargs="+")
    p.add_argument("--model", default="anthropic/claude-sonnet-4.5",
                   help="OpenRouter ids are vendor-namespaced, e.g. openai/gpt-5.1")
    p.add_argument("--provider", choices=["openrouter", "anthropic", "openai"],
                   help="default: openrouter if OPENROUTER_API_KEY is set")
    p.add_argument("--repeat", type=int, default=1, help="check determinism")
    p.add_argument("--max-tokens", type=int, default=8000)
    p.add_argument("--mode", choices=["json", "prose", "both"], default="json",
                   help="json: structured verdict only (default)")
    p.add_argument("--reasoning", choices=["none", "low", "medium", "high", "max"],
                   help="reasoning effort, where the model supports it "
                        "(OpenRouter only); several default to none")
    p.add_argument("--force", action="store_true", help="ignore the cache")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("table", help="tab-separated summary of all results")
    p.add_argument("instance_id", nargs="+")
    p.set_defaults(func=cmd_table)

    p = sub.add_parser("key", help="reveal which pack was which")
    p.add_argument("instance_id", nargs="+")
    p.set_defaults(func=cmd_key)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
