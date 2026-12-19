"""Experiment 4, Part A: issue intent spec from the issue + Experiment 3 retrieved evidence.

    python experiment-4c/part_a/generate_spec.py --batch 00 --dry-run
    python experiment-4c/part_a/generate_spec.py --batch 00

Reads (from Experiment 3, unchanged):
  experiment-3b/outputs/stage_a/<id>/instance.json            issue text
  experiment-3b/outputs/stage_a/<id>/retrieved_evidence.json  evidence (role: diagnostic / specification)
Writes experiment-4c/outputs/part_a/<id>/issue_spec.json
(--save-as NAME writes dev_versions/issue_spec_NAME.json instead).
--dry-run prints the prompt and makes no LLM call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parents[1]           # experiment-4c/
ROOT = EXP.parent
EXP3_A = ROOT / "experiment-3b" / "outputs" / "stage_a"
OUT = EXP / "outputs" / "part_a"
PROMPT_FILE = EXP / "prompts" / "issue_spec.md"
LLM_CACHE = ROOT / "cache" / "experiment-4c" / "llm" / "A_issue_spec"
STEP = "A_issue_spec"

for p in (ROOT, ROOT / "experiment-3" / "stage_a"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from intent_comparison.transport import extract_json  # noqa: E402
from llm import call  # noqa: E402  (Experiment 3 OpenRouter wrapper: cache, supported-parameter rule)

KINDS = (("preconditions", "PRE"), ("postconditions", "POST"), ("invariants", "INV"))


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def batch_ids(batch: str) -> list[str]:
    name = batch if batch.startswith("batch_") else f"batch_{batch}"
    return (EXP / "exp_population" / "batches" / f"{name}.txt").read_text().split()


def load_prompt() -> tuple[str, str, str]:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user


def format_items(items: list[dict], show_notes: bool) -> str:
    if not items:
        return "(none)"
    out = []
    for e in items:
        if e["type"] == "execution_log":
            head = (f"{e['evidence_id']} [execution_log] output of a reproduction command in the unpatched "
                    f"repository: `{e.get('command')}` (exit code {e.get('exit_code')})")
        else:
            head = f"{e['evidence_id']} [{e['type']}] {e['file_path']} lines {e['start_line']}-{e['end_line']}"
        block = f"{head}\n```\n{e['content']}\n```"
        if show_notes and e.get("relevance"):
            block += f"\nRetrieval note: {e['relevance']}"
        out.append(block)
    return "\n\n".join(out)


def build_prompt(template: str, issue: str, evidence: list[dict], show_notes: bool) -> str:
    diag = [e for e in evidence if e["role"] == "diagnostic"]
    spec = [e for e in evidence if e["role"] == "specification"]
    return (template.replace("{DIAGNOSTIC_EVIDENCE}", format_items(diag, show_notes))
                    .replace("{SPECIFICATION_EVIDENCE}", format_items(spec, show_notes))
                    .replace("{ISSUE}", issue))


ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))


def norm(text: str) -> str:
    """Whitespace collapsed; zero-width characters removed (Django Trac issues put U+200B before links)."""
    return " ".join(text.translate(ZERO_WIDTH).split())


def validate(answer, issue: str, evidence_ids: set[str]) -> tuple[list[str], list[str], dict]:
    """Returns (errors, warnings, spec). Errors trigger a new attempt."""
    if not isinstance(answer, dict):
        return ["response is not a JSON object"], [], {}
    errors, warnings, spec = [], [], {}
    issue_n = norm(issue)
    for key, prefix in KINDS:
        items = answer.get(key)
        if not isinstance(items, list):
            errors.append(f"{key}: missing or not a list")
            spec[key] = []
            continue
        seen, clean = set(), []
        for it in items:
            if not isinstance(it, dict):
                errors.append(f"{key}: item is not an object")
                continue
            iid = it.get("id")
            if not isinstance(iid, str) or not re.fullmatch(rf"{prefix}-\d+", iid):
                errors.append(f"{key}: bad id {iid!r} (expected {prefix}-<n>)")
            elif iid in seen:
                errors.append(f"{key}: duplicate id {iid}")
            seen.add(iid)
            if not isinstance(it.get("statement"), str) or not it["statement"].strip():
                errors.append(f"{iid}: empty statement")
            q = it.get("issue_quote")
            if not isinstance(q, str) or not q.strip():
                errors.append(f"{iid}: empty issue_quote")
            elif norm(q) not in issue_n:
                errors.append(f"{iid}: issue_quote is not a verbatim excerpt of the issue")
            if it.get("basis") not in ("explicit", "inferred"):
                errors.append(f"{iid}: basis must be explicit or inferred, got {it.get('basis')!r}")
            ev = it.get("evidence_ids")
            if not isinstance(ev, list) or not all(isinstance(x, str) for x in ev):
                errors.append(f"{iid}: evidence_ids must be a list of ids")
            else:
                bad = [x for x in ev if x not in evidence_ids]
                if bad:
                    errors.append(f"{iid}: unknown evidence ids {bad}")
            clean.append({k: it.get(k) for k in
                          (["id", "given"] if prefix == "POST" else ["id"])
                          + ["statement", "issue_quote", "basis", "evidence_ids"]})
        spec[key] = clean
    pre_ids = {i["id"] for i in spec.get("preconditions", [])}
    if not spec.get("preconditions"):
        errors.append("no preconditions")
    if not spec.get("postconditions"):
        errors.append("no postconditions")
    used = set()
    for it in spec.get("postconditions", []):
        g = it.get("given")
        if not isinstance(g, list) or not g or not all(isinstance(x, str) for x in g):
            errors.append(f"{it['id']}: given must be a non-empty list of PRE ids")
            continue
        bad = [x for x in g if x not in pre_ids]
        if bad:
            errors.append(f"{it['id']}: given names unknown preconditions {bad}")
        used.update(g)
    for p in sorted(pre_ids - used):
        warnings.append(f"{p} is not used by any postcondition")
    return errors, warnings, spec


def run_one(iid: str, cfg: dict, top: dict, version: str, system: str, template: str,
            force: bool, dry_run: bool, save_as: str | None) -> str:
    issue = read_json(EXP3_A / iid / "instance.json")["problem_statement"]
    ev_path = EXP3_A / iid / "retrieved_evidence.json"
    evidence = read_json(ev_path)["evidence"]
    prompt = build_prompt(template, issue, evidence, cfg["show_relevance_notes"])
    if dry_run:
        print(f"===== {iid} =====\n[SYSTEM]\n{system}\n\n[USER]\n{prompt}\n")
        return "dry-run"
    ev_ids = {e["evidence_id"] for e in evidence}
    attempts, spec, sent, warnings = [], {}, None, []
    for n in range(1, top["max_attempts"] + 1):
        try:
            resp = call(prompt, system=system, model=cfg["model"], reasoning=cfg["reasoning"],
                        max_tokens=top["max_tokens"], cache_dir=LLM_CACHE, prompt_version=version,
                        seed=cfg.get("seed"), force=force, variant=f"attempt{n}")
            sent = resp.params
        except RuntimeError as exc:
            attempts.append({"attempt": n, "errors": [str(exc)]})
            continue
        errors, warnings, spec = validate(extract_json(resp.text), issue, ev_ids)
        attempts.append({"attempt": n, "cached": resp.cached, "seconds": round(resp.seconds, 1),
                         "served_model": resp.served_model, "usage": resp.usage, "errors": errors})
        if not errors:
            break
    ok = bool(attempts) and not attempts[-1]["errors"]
    out = OUT / iid / (f"dev_versions/issue_spec_{save_as}.json" if save_as else "issue_spec.json")
    write_json(out, {
        "instance_id": iid,
        "step": STEP,
        "status": "ok" if ok else "failed",
        "model": cfg["model"],
        "reasoning": cfg["reasoning"],
        "sent_params": sent,
        "temperature": (sent or {}).get("temperature", "not supported by model"),
        "max_tokens": top["max_tokens"],
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256((system + "\n" + prompt).encode("utf-8")).hexdigest(),
        "show_relevance_notes": cfg["show_relevance_notes"],
        "evidence_source": str(ev_path.relative_to(ROOT)),
        "evidence_sha256": hashlib.sha256(ev_path.read_bytes()).hexdigest(),
        "evidence_ids": {"diagnostic": [e["evidence_id"] for e in evidence if e["role"] == "diagnostic"],
                         "specification": [e["evidence_id"] for e in evidence if e["role"] == "specification"]},
        "attempts": attempts,
        "warnings": warnings if ok else [],
        "counts": {k: len(spec.get(k, [])) for k, _ in KINDS} if ok else None,
        **({k: spec.get(k, []) for k, _ in KINDS} if ok else {}),
    })
    return ("ok" if ok else "failed") + \
        (f" (PRE={len(spec['preconditions'])}, POST={len(spec['postconditions'])}, "
         f"INV={len(spec['invariants'])}, attempts={len(attempts)})" if ok else f" (attempts={len(attempts)})")


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true", help="ignore the LLM cache")
    parser.add_argument("--dry-run", action="store_true", help="print prompts, no LLM call")
    parser.add_argument("--model")
    parser.add_argument("--reasoning")
    parser.add_argument("--save-as")
    args = parser.parse_args()
    top = yaml.safe_load((EXP / "config" / "part_a.yaml").read_text(encoding="utf-8"))
    cfg = dict(top["spec"])
    if args.model:
        cfg["model"] = args.model
    if args.reasoning:
        cfg["reasoning"] = args.reasoning
    version, system, template = load_prompt()
    file_sha = hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()
    if cfg.get("frozen_prompt_sha256") and (file_sha != cfg["frozen_prompt_sha256"]
                                            or version != cfg.get("frozen_prompt_version")):
        raise SystemExit(f"prompt file is not the frozen {cfg.get('frozen_prompt_version')}; not running")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        print(f"{iid}: {run_one(iid, cfg, top, version, system, template, args.force, args.dry_run, args.save_as)}")


if __name__ == "__main__":
    main()
