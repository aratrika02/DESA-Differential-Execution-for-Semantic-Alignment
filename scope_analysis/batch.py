"""Run Stages 0-3 of the scope analyser over a batch file of instance ids.

    python -m scope_analysis.cli batch seeds/batch_01_intent.txt
    python -m scope_analysis.cli batch seeds/batch_01_intent.txt --resume
    python -m scope_analysis.cli batch seeds/batch_01_intent.txt --stages 2,3

Each instance goes through the stages in order, using the same commands as a
single-instance run (Stage 0 = `run` [extract, relate, diff] then `stage0`) (so every stage still writes its own log under
logs/scope/<id>/).  A failed stage is recorded and that instance's later
stages are skipped; the batch moves on to the next instance.

Kept per batch (name = the batch file's stem):
    outputs/batches/<name>/status.json   which stage of which instance finished
    outputs/batches/<name>/summary.md    one row per instance, plus checks
    outputs/batches/<name>/summary.csv   the same, machine-readable
    logs/scope/batches/<name>-<time>.log everything printed during the batch

--resume skips an instance-stage only if THIS batch recorded it as finished
and its output file is still there and unchanged since; once a stage re-runs,
every later stage of that instance re-runs too.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
import sys
import time
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

STAGES = (0, 1, 2, 3)
ARMS = ("gold", "candidate")


def read_batch(path: Path) -> list[str]:
    ids = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and line not in ids:
            ids.append(line)
    if not ids:
        raise SystemExit(f"{path} lists no instance ids")
    return ids


def parse_stages(text: str) -> list[int]:
    out: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.update(range(int(lo), int(hi) + 1))
        else:
            out.add(int(part))
    bad = sorted(out - set(STAGES))
    if bad or not out:
        raise SystemExit(f"--stages must name stages 0-3 (got {text!r})")
    return sorted(out)


# --------------------------------------------------------------------------
# what each stage must produce
# --------------------------------------------------------------------------

def stage_outputs(stage: int, iid: str, outputs: Path) -> list[Path]:
    scope = outputs / "scope" / iid
    static = outputs / "static" / iid
    return {
        0: [static / arm / "stage0_scope.json" for arm in ARMS],
        1: [scope / "expected_scope.json"],
        2: [scope / arm / "scope_profile.json" for arm in ARMS],
        3: [scope / "scope_alignment.json"],
    }[stage]


def _fresh(paths: list[Path], since: float) -> bool:
    return all(p.exists() and p.stat().st_mtime >= since - 1 for p in paths)


def _fingerprint(paths: list[Path]) -> list[float]:
    return [round(p.stat().st_mtime, 3) if p.exists() else -1.0 for p in paths]


# --------------------------------------------------------------------------
# running one stage
# --------------------------------------------------------------------------

def _call_cli(argv: list[str]) -> int:
    from . import cli
    try:
        return int(cli.main(argv) or 0)
    except SystemExit as exc:
        if exc.code not in (None, 0):
            print(exc.code if isinstance(exc.code, str) else f"exit {exc.code}")
        return 0 if exc.code in (None, 0) else (exc.code if isinstance(exc.code, int) else 1)
    except Exception:                                      # noqa: BLE001
        traceback.print_exc()
        return 1


def stage_argv(stage: int, iid: str, opts) -> list[str]:
    common = ["--work", str(opts.work), "--outputs", str(opts.outputs),
              "--log-dir", str(opts.log_dir)]
    llm = ["--model", opts.model, "--reasoning", opts.reasoning,
           "--max-tokens", str(opts.max_tokens)]
    if stage == 0:
        return common + ["run", iid, "--cache", str(opts.cache)] + (
            ["--codeql", opts.codeql] if opts.codeql else [])
    if stage == "0b":                     # rebuild the manifests from what `run` produced
        return common + ["stage0", iid]
    if stage == 1:
        return common + ["stage1", iid, *llm] + (["--with-codeql"] if opts.stage1_codeql else []) \
            + (["--codeql", opts.codeql] if opts.codeql and opts.stage1_codeql else [])
    if stage == 2:
        return common + ["stage2", iid]
    return common + ["stage3", iid, *llm]


def run_stage(stage: int, iid: str, opts) -> dict:
    started = time.time()
    code = _call_cli(stage_argv(stage, iid, opts))
    if stage == 0 and code == 0:
        code = _call_cli(stage_argv("0b", iid, opts))
    produced = stage_outputs(stage, iid, Path(opts.outputs))
    ok = code == 0 and _fresh(produced, started)
    note = "" if ok else ("exit status %d" % code if code else "expected output was not written")
    return {"status": "ok" if ok else "failed", "note": note,
            "seconds": round(time.time() - started, 1),
            "finished": _dt.datetime.now().isoformat(timespec="seconds"),
            "outputs": [str(p) for p in produced], "fingerprint": _fingerprint(produced)}


# --------------------------------------------------------------------------
# the batch
# --------------------------------------------------------------------------

def run_batch(opts) -> int:
    from .runlog import _Tee

    ids = read_batch(opts.batch_file)
    stages = parse_stages(opts.stages)
    name = Path(opts.batch_file).stem
    out_dir = Path(opts.outputs) / "batches" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    status_path = out_dir / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}

    prepared = {p.name for p in Path(opts.work).iterdir() if p.is_dir()} \
        if Path(opts.work).is_dir() else set()
    missing = [i for i in ids if i not in prepared]
    if missing:
        raise SystemExit(f"not prepared under {opts.work}: {' '.join(missing)} (nothing was run)")

    if opts.dry_run:
        print(f"batch {name}: {len(ids)} instance(s), stages {','.join(map(str, stages))}")
        for iid in ids:
            plan, reran = [], False
            for s in stages:
                rec = status.get(iid, {}).get(f"stage{s}")
                skip = opts.resume and not reran and _still_done(rec, s, iid, opts)
                reran = reran or not skip
                plan.append(f"{s}:{'skip' if skip else 'run'}")
            print(f"  {iid:<32} {' '.join(plan)}")
        return 0

    log_dir = Path(opts.log_dir) / "batches"
    log_dir.mkdir(parents=True, exist_ok=True)
    started = _dt.datetime.now()
    log_path = log_dir / f"{name}-{started.strftime('%Y%m%d-%H%M%S')}.log"
    failed: list[str] = []
    with log_path.open("w", encoding="utf-8", buffering=1) as handle:
        out, err = _Tee(sys.stdout, handle), _Tee(sys.stderr, handle)
        with redirect_stdout(out), redirect_stderr(err):
            print(f"## batch {name}   {len(ids)} instance(s)   stages "
                  f"{','.join(map(str, stages))}   started {started.isoformat(timespec='seconds')}"
                  + ("   (resume)" if opts.resume else ""))
            for n, iid in enumerate(ids, 1):
                print(f"\n## [{n}/{len(ids)}] {iid}")
                record = status.setdefault(iid, {})
                reran = False                 # a re-run stage makes every later one stale
                for s in stages:
                    key = f"stage{s}"
                    if opts.resume and not reran and _still_done(record.get(key), s, iid, opts):
                        print(f"## {iid} stage {s}: already done in this batch, skipped")
                        continue
                    earlier = [f"stage{e}" for e in STAGES if e < s
                               and record.get(f"stage{e}", {}).get("status") == "failed"]
                    if earlier:
                        record[key] = {"status": "skipped",
                                       "note": f"{earlier[-1]} failed", "fingerprint": []}
                        print(f"## {iid} stage {s}: skipped ({earlier[-1]} failed)")
                        continue
                    print(f"## {iid} stage {s}: running")
                    reran = True
                    record[key] = run_stage(s, iid, opts)
                    print(f"## {iid} stage {s}: {record[key]['status']} "
                          f"({record[key]['seconds']}s){' -- ' + record[key]['note'] if record[key]['note'] else ''}")
                    _save(status_path, status)
                if any(r.get("status") == "failed" for r in record.values()):
                    failed.append(iid)
            _save(status_path, status)
            rows = [summary_row(iid, status.get(iid, {}), Path(opts.outputs)) for iid in ids]
            write_summary(out_dir, name, rows)
            print("\n" + render_summary(name, rows))
            elapsed = (_dt.datetime.now() - started).total_seconds()
            print(f"\n## finished in {elapsed / 60:.1f} min; summary: {out_dir / 'summary.md'}"
                  f"; log: {log_path}")
            if failed:
                print(f"!! instances with a failed stage: {' '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


def _still_done(rec: dict | None, stage: int, iid: str, opts) -> bool:
    if not rec or rec.get("status") != "ok":
        return False
    produced = stage_outputs(stage, iid, Path(opts.outputs))
    return rec.get("fingerprint") == _fingerprint(produced)


def _save(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------

def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def summary_row(iid: str, record: dict, outputs: Path) -> dict:
    static, scope = outputs / "static" / iid, outputs / "scope" / iid
    row = {"instance": iid}
    for s in STAGES:
        row[f"stage{s}"] = record.get(f"stage{s}", {}).get("status", "-")
    checks: list[str] = []

    s0 = {arm: _load(static / arm / "stage0_scope.json").get("coverage", {}) for arm in ARMS}
    row["codeql"] = "/".join(s0[a].get("codeql_status", "-") for a in ARMS)
    row["edit_sites"] = "/".join(str(s0[a].get("direct_edit_sites", "-")) for a in ARMS)
    for arm in ARMS:
        if s0[arm] and s0[arm].get("codeql_status") != "available":
            checks.append(f"stage0 {arm}: CodeQL {s0[arm].get('codeql_status')}")
        unmapped = s0[arm].get("changed_lines", {}).get("unmapped")
        if unmapped:
            checks.append(f"stage0 {arm}: {unmapped} changed line(s) unmapped")

    cov = _load(scope / "stage1_meta.json").get("steps", {}).get("expected_scope", {}).get("coverage", {})
    if cov:
        row["issue_items"] = f"{cov.get('items_grounded')}/{cov.get('items')}"
        row["locations"] = cov.get("mappings")
        rejected = (cov.get("spec_items_rejected") or 0) + (cov.get("grounding_items_rejected") or 0)
        if rejected:
            checks.append(f"stage1: {rejected} item(s) rejected")
        if cov.get("items_unresolved"):
            checks.append(f"stage1: {cov['items_unresolved']} item(s) without a location")
    else:
        row["issue_items"] = row["locations"] = "-"

    s2 = _load(scope / "stage2_meta.json").get("arms", {})
    row["definition_sites"] = "/".join(
        str(s2.get(a, {}).get("summary_counts", {}).get("definition_sites", "-")) for a in ARMS)
    for arm in ARMS:
        gaps = s2.get(arm, {}).get("summary_counts", {}).get("coverage_gaps")
        if gaps:
            checks.append(f"stage2 {arm}: {gaps} coverage gap(s)")

    al = _load(scope / "scope_alignment.json")
    if record.get("stage3", {}).get("status") in {"failed", "skipped"}:
        al = {}                       # the saved file is from an earlier run: don't report it
        checks.append("stage3 did not finish: no current verdict")
    row["verdict"] = al.get("verdict", "-")
    row["source"] = al.get("verdict_source", "-")
    row["margin"] = al.get("margin") or ""
    rule = al.get("rule") or {}
    row["rule"] = rule.get("verdict", "-") + (f" ({rule['margin']})" if rule.get("margin") else "")
    judge = al.get("judge") or {}
    runs = judge.get("runs") or []
    scores = [r.get("score_for_gold") for r in runs]
    row["orderings"] = (" / ".join("-" if s is None else f"{s:+d}" for s in scores)
                        + (f" ({judge.get('agreement')})" if judge.get("agreement") else "")
                        if runs else "-")
    adj = judge.get("adjudication")
    if adj and adj.get("score_for_gold") is not None:
        row["orderings"] += f", third call {adj['score_for_gold']:+d}"
    if judge and al.get("judge_agrees_with_rule") is False:
        checks.append("stage3: judge and rule differ")
    if judge.get("agreement") in {"opposite_adjudicated", "opposite_unresolved"}:
        checks.append("stage3: the orderings split; settled by a third call"
                      if judge["agreement"] == "opposite_adjudicated"
                      else "stage3: the orderings split and the third call failed")
    if judge.get("agreement") in {"single_answer", "no_valid_answer"}:
        checks.append(f"stage3: {judge['agreement'].replace('_', ' ')}")
    if any(not r.get("valid") for r in runs):
        checks.append("stage3: a judge answer failed validation")
    if any(r.get("repaired") for r in runs):
        checks.append("stage3: a judge answer needed a repair round")
    row["checks"] = "; ".join(checks)
    return row


COLUMNS = ("instance", "stage0", "stage1", "stage2", "stage3", "codeql", "edit_sites",
           "issue_items", "locations", "definition_sites", "verdict", "source", "margin",
           "rule", "orderings", "checks")


def write_summary(out_dir: Path, name: str, rows: list[dict]) -> None:
    with (out_dir / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in COLUMNS})
    (out_dir / "summary.md").write_text(render_summary(name, rows, markdown=True) + "\n",
                                        encoding="utf-8")


def render_summary(name: str, rows: list[dict], markdown: bool = False) -> str:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.get("verdict", "-")] = counts.get(row.get("verdict", "-"), 0) + 1
    header = f"batch {name}: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    if markdown:
        cols = ("instance", "stage0", "stage1", "stage2", "stage3", "verdict", "rule",
                "orderings", "checks")
        lines = [f"# Scope analysis -- {name}", "", header, "",
                 "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
        lines += ["", "stage columns: ok / failed / skipped / - (not run in this batch); "
                      "codeql, edit sites and definition sites are gold/candidate"]
        detail = ("instance", "codeql", "edit_sites", "issue_items", "locations",
                  "definition_sites", "source", "margin")
        lines += ["", "| " + " | ".join(detail) + " |", "|" + "---|" * len(detail)]
        lines += ["| " + " | ".join(str(r.get(c, "")) for c in detail) + " |" for r in rows]
        return "\n".join(lines)
    out = [f"== {header}",
           f"   {'instance':<30} {'0':<3}{'1':<3}{'2':<3}{'3':<3} {'verdict':<24} {'rule':<26} checks"]
    mark = {"ok": "✓", "failed": "✗", "skipped": "·", "-": "-"}
    for r in rows:
        stages = "".join(f"{mark.get(r.get(f'stage{s}', '-'), '?'):<3}" for s in STAGES)
        out.append(f"   {r['instance']:<30} {stages} {r.get('verdict', '-'):<24} "
                   f"{r.get('rule', '-'):<26} {r.get('checks', '')}")
    return "\n".join(out)
