"""Readable, saved logs for the static pipeline and Stage 0.

The console output of `extract`, `relate` and `diff` is the easiest way to
read an instance, but it used to vanish with the terminal.  `run` tees it into
``logs/scope/<instance>/<timestamp>.log`` (and ``latest.log``), then appends a
plain-text Stage 0 section rendered from ``stage0_scope.json``.  `report`
renders that Stage 0 section again from stored output without re-running.
"""

from __future__ import annotations

import datetime as _dt
import io
import json
import os
import shutil
import subprocess
import sys
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Iterable

DEFAULT_STEPS = ("extract", "relate", "diff")
MARK = {"modified": "~", "added": "+", "removed": "-",
        "documentation_only": "d", "formatting_only": "f"}


class _Tee(io.TextIOBase):
    """Write to the terminal and the log file at the same time."""

    def __init__(self, *streams):
        self._streams = streams

    def write(self, text: str) -> int:
        for stream in self._streams:
            stream.write(text)
        return len(text)

    def flush(self) -> None:
        for stream in self._streams:
            stream.flush()


def prepared_instances(work: Path) -> list[str]:
    return sorted(p.parent.name for p in Path(work).glob("*/input_manifest.json"))


def run_instance(
    instance_id: str,
    *,
    work: Path,
    outputs: Path,
    log_root: Path,
    steps: Iterable[str] = DEFAULT_STEPS,
    cache: Path = Path("cache"),
    codeql: str | None = None,
    limit: int = 40,
    top: int = 15,
) -> tuple[Path, int]:
    """Run the static steps for one instance, saving everything printed."""
    from static_analysis import cli as static_cli

    folder = Path(log_root) / instance_id
    folder.mkdir(parents=True, exist_ok=True)
    started = _dt.datetime.now()
    path = folder / f"{started.strftime('%Y%m%d-%H%M%S')}.log"
    common = ["--work", str(work), "--outputs", str(outputs)]
    status = 0
    # Line-buffered: the log grows while the run is going, and survives a crash.
    with path.open("w", encoding="utf-8", buffering=1) as handle:
        out, err = _Tee(sys.stdout, handle), _Tee(sys.stderr, handle)
        with redirect_stdout(out), redirect_stderr(err):
            print(f"# {instance_id}   started {started.isoformat(timespec='seconds')}"
                  f"   code {_git_commit()}   steps {','.join(steps)}")
            try:
                for step in steps:
                    extra = {"relate": ["--cache", str(cache)]
                                        + (["--codeql", codeql] if codeql else []),
                             "diff": ["--limit", str(limit)]}.get(step, [])
                    argv = [step, instance_id, *extra]
                    print(f"\n$ python -m static_analysis.cli {' '.join(argv)}")
                    status = _call(static_cli.main, common + argv)
                    if status:
                        print(f"\n!! `{step}` exited with status {status}; later steps skipped")
                        break
                if not status:
                    print()
                    print(render_stage0(instance_id, Path(outputs), top=top))
            except KeyboardInterrupt:
                print("\n!! interrupted -- this log is incomplete")
                raise
            finally:
                elapsed = (_dt.datetime.now() - started).total_seconds()
                print(f"\n# finished in {elapsed:.0f}s, status {status}")
                out.flush()
                shutil.copyfile(path, folder / "latest.log")
    return path, status


def _call(main, argv) -> int:
    try:
        return int(main(argv) or 0)
    except SystemExit as exc:            # the CLI reports problems this way
        if exc.code not in (None, 0):
            print(exc.code if isinstance(exc.code, str) else f"exit {exc.code}")
        return 0 if exc.code in (None, 0) else (exc.code if isinstance(exc.code, int) else 1)
    except Exception:                     # noqa: BLE001 -- keep the traceback in the log
        traceback.print_exc()
        return 1


def _git_commit() -> str:
    """Commit the code ran on, marked when the working tree differs from it.

    Code is not committed after every change, so the hash alone could point
    at older code than what actually ran.
    """
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
            check=True, env=env,
        ).stdout.strip() or "unknown"
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", ".", ":(exclude)outputs",
             ":(exclude)logs", ":(exclude)work", ":(exclude)cache"],
            capture_output=True, text=True, check=True, env=env,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{commit}+uncommitted-changes" if dirty else commit


# --------------------------------------------------------------------------
# Stage 0 as text
# --------------------------------------------------------------------------

def render_stage0(instance_id: str, outputs: Path, top: int = 15) -> str:
    static_dir = Path(outputs) / "static" / instance_id
    lines = [f"== {instance_id}   stage 0 scope"]
    for arm in ("gold", "candidate"):
        path = static_dir / arm / "stage0_scope.json"
        if not path.exists():
            lines.append(f"   {arm:<10} no stage0_scope.json -- run extract first")
            continue
        lines.extend(render_arm(json.loads(path.read_text(encoding="utf-8")), top=top))
    lines.append(f"\n   -> {static_dir}")
    return "\n".join(lines)


def render_arm(payload: dict, top: int = 15) -> list[str]:
    c = payload["coverage"]
    files = payload["file_changes"]
    pad = "       "
    out = [
        "",
        f"   {payload['arm']:<10} codeql={c['codeql_status']}   "
        f"unmapped lines={c['changed_lines'].get('unmapped', '?')}   "
        f"files={len(files)} ({c['changed_files_structurally_analysed']} analysed)   "
        f"edit sites={c['direct_edit_sites']}",
    ]
    if c["codeql_status"] != "available":
        out.append(f"{pad}codeql      {c['codeql_reason']}")

    def symbol_rows(title, records):
        if not records:
            return
        for index, item in enumerate(records):
            name = _short(item["qname"], item.get("module"))
            out.append(f"{pad}{title if index == 0 else '':<11} "
                       f"{MARK.get(item['change'], '?')} {name:<44} "
                       f"{item['definition_role']:<16} {','.join(item['facets'])}")

    symbol_rows("edited", payload["edited_symbols"])
    symbol_rows("doc-only", payload["documentation_only_symbols"])
    symbol_rows("format-only", payload.get("formatting_only_symbols", []))

    for index, site in enumerate(s for s in payload["edit_sites"] if s["kind"] == "file_scope"):
        span = site["after_span"] or site["before_span"] or {}
        where = f"{span.get('file', '?')}:{span.get('start_line', '?')}"
        if span.get("end_line") not in (None, span.get("start_line")):
            where += f"-{span['end_line']}"
        kinds = ",".join(site.get("statement_kinds") or []) or "-"
        out.append(f"{pad}{'line sites' if index == 0 else '':<11} {where:<46} "
                   f"{site.get('edit_nature', '?'):<18} {kinds}")

    modules = {item["stable_id"]: item.get("module")
               for item in payload["edited_symbols"]}
    for side in ("base", "arm"):
        seeds = payload["seed_manifest"][side]
        text = " | ".join(
            f"{_short(s['qname'], modules.get(s['stable_id']) or _module_of(s['stable_id']))} "
            f"{s['span']['start_line']}-{s['span']['end_line']}"
            for s in seeds if s["span"]) or "(none)"
        out.append(f"{pad}{'seeds' if side == 'base' else '':<11} {side:<5} {text}")

    for index, item in enumerate(payload["changed_artifacts"]):
        out.append(f"{pad}{'artifacts' if index == 0 else '':<11} {item['path']:<46} "
                   f"{item['role']:<22} {item.get('verification_status', '')}")
    if c.get("ignored_untracked_files"):
        out.append(f"{pad}{'ignored':<11} {', '.join(c['ignored_untracked_files'])}")

    # Most direct first: production before tests, callers before upstream,
    # then by call-graph distance.
    affected = sorted(payload["affected_symbols"], key=lambda item: (
        item.get("role") != "production_source", item["relation"] != "caller",
        item.get("min_distance", 0), item["qname"]))
    out.append(f"{pad}{'affected':<11} {len(affected):<4} "
               f"{_counts(c.get('affected_by_role', {}))}   "
               f"{_counts(c.get('affected_by_call_form', {}))}")
    for item in affected[:top]:
        how = item.get("call_form") or item.get("reached_through") or ""
        distance = f"d={item['min_distance']}" if "min_distance" in item else ""
        out.append(f"{pad}{'':<11}   {item['relation']:<18} {how:<20} {distance:<4} "
                   f"{item.get('role', ''):<17} {item['qname']}  <- "
                   f"{item['connected_to'].rsplit('.', 1)[-1]}")
    if len(affected) > top:
        out.append(f"{pad}{'':<11}   ... {len(affected) - top} more "
                   f"(report --top {len(affected)} to show all)")

    downstream = payload.get("downstream_dependencies", [])
    out.append(f"{pad}{'downstream':<11} {len(downstream):<4} "
               f"{_counts(c.get('downstream_by_role', {}))}")
    for item in downstream[:top]:
        out.append(f"{pad}{'':<11}   {item['relation']:<18} {item['qname']}  <- "
                   f"{item['connected_to'].rsplit('.', 1)[-1]}")
    if len(downstream) > top:
        out.append(f"{pad}{'':<11}   ... {len(downstream) - top} more")

    gaps = c["gaps"]
    if not gaps:
        out.append(f"{pad}{'gaps':<11} none")
    for index, gap in enumerate(gaps):
        detail = (gap.get("path") or gap.get("edit") or "")
        if gap.get("stable_id"):
            detail = f"{detail} {gap['stable_id'].split('|')[2].rsplit('.', 1)[-1]}".strip()
        if gap.get("statement_kinds"):
            detail += f" ({','.join(gap['statement_kinds'])})"
        out.append(f"{pad}{'gaps' if index == 0 else '':<11} {gap['kind']:<40} {detail}")
    return out


def _module_of(stable_id: str) -> str | None:
    return stable_id.split("|", 1)[0] if "|" in stable_id else None


def _short(qname: str, module: str | None = None) -> str:
    if module and qname.startswith(module + "."):
        return qname[len(module) + 1:]
    parts = qname.split(".")
    return ".".join(parts[-2:]) if len(parts) > 2 else qname


def _counts(counter: dict) -> str:
    return ", ".join(f"{key} {value}" for key, value in sorted(counter.items())) or ""
