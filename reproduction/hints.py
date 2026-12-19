"""Hints for fault localization from the checked reproduction script (2026-12-12).

Per instance, in a Modal sandbox (git history cleaned and checked): our tracer (function mode) runs the
newest checked repro_out/<id>/<run>/reproduce.py on the BUGGY code, from /tmp/repro, PYTHONHASHSEED=0, repo
first on the import path; sandbox_tools/hint_builder.py turns the trace into at most K hints (rule C:
exception chain of the reported exception, traced functions named in the issue, then BM25 on the issue).
Patch-blind: issue text + the reproducer's own script only.

  python -m reproduction.hints --ids ID ... [--k 10]
Writes, next to reproduce.py: hints.json (list for `fault_localization.cli run --hints`), hints_details.json
(trace summary, exception chain, where each hint came from). Then:
  python -m fault_localization.cli run --instance-id ID --hints repro --out fault_loc_eval/runs_repro_hints
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

from .cli import ROOT, load_cfg, load_instance
from .gold_check import latest_run

TOOL = Path(__file__).resolve().parent / "sandbox_tools" / "hint_builder.py"


def tagged(text, tag):
    for line in reversed((text or "").splitlines()):
        if line.startswith(tag):
            return json.loads(line[len(tag):])
    return None


def build(ex, src: str, issue: str, k: int, timeout: int = 300) -> dict:
    ex.write_file(f"{ex.tools_dir}/hint_builder.py", TOOL.read_text(encoding="utf-8"))
    ex.write_file(f"{ex.repro_dir}/reproduce.py", src)
    ex.write_file(f"{ex.trace_dir}/issue.txt", issue)
    out = f"{ex.trace_dir}/hints_trace.jsonl"
    pp = f"PYTHONPATH={shlex.quote(ex.repo_dir)}${{PYTHONPATH:+:$PYTHONPATH}}"
    r = ex.run(ex.env_prefix + f"cd {shlex.quote(ex.repro_dir)} && PYTHONHASHSEED=0 {pp} timeout {timeout + 30} "
               f"{ex.python} {ex.tools_dir}/tracer.py --mode function --root {shlex.quote(ex.repo_dir)} --out {out} "
               f"--max-events 200000 --timeout {timeout} --script {ex.repro_dir}/reproduce.py", timeout=timeout + 90)
    summary = tagged(r["stdout"], "TRACE_SUMMARY:") or {"error": (r["stdout"] + r["stderr"])[-2000:]}
    h = ex.run(f"{ex.tools_python} {ex.tools_dir}/hint_builder.py {out} {ex.trace_dir}/issue.txt "
               f"{shlex.quote(ex.repo_dir)} {k}", timeout=600)
    built = tagged(h["stdout"], "HINTS:") or {"hints": [], "notes": {"error": (h["stdout"] + h["stderr"])[-2000:]}}
    prog = r["stdout"].rsplit("TRACE_SUMMARY:", 1)[0]
    return {"hints": built["hints"], "notes": built["notes"], "marker_in_traced_run":
            "BUG_REPRODUCED" in prog.strip().splitlines()[-1:] if prog.strip() else False,
            "trace_summary": {x: summary.get(x) for x in ("status", "exit_code", "events", "truncated", "seconds",
                                                           "functions_called_total", "error")}}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reproduction.hints")
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    from code_analysis.executor import ModalExecutor
    for iid in a.ids:
        try:
            run_dir = latest_run(ROOT / cfg["paths"]["out"], iid)
            status = json.loads((run_dir / "reproduction.json").read_text(encoding="utf-8")).get("status")
            if status != "reproduced":
                print(f"{iid}: skipped (reproduction status {status}; hints only from checked scripts)")
                continue
            src = (run_dir / "reproduce.py").read_text(encoding="utf-8")
            inst = load_instance(cfg, iid)
            ex = ModalExecutor(iid, cfg["sandbox"], inst["base_commit"])
            try:
                hist = ex.prepare_history()
                if hist["problems"]:
                    print(f"{iid}: ERROR git history not clean: {hist['problems']}")
                    continue
                ex.install_tools()
                res = build(ex, src, inst["problem_statement"], a.k)
            finally:
                ex.close()
        except Exception as e:
            print(f"{iid}: ERROR {type(e).__name__}: {e}")
            continue
        (run_dir / "hints.json").write_text(json.dumps(res["hints"], indent=2), encoding="utf-8")
        (run_dir / "hints_details.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        src_count = {}
        for h in res["hints"]:
            src_count[h["source"]] = src_count.get(h["source"], 0) + 1
        ch = (res["notes"].get("exception_chain") or {}).get("type")
        print(f"{iid}: {len(res['hints'])} hints {src_count}, exception chain: {ch or '-'}, traced functions "
              f"{res['notes'].get('traced_functions')}, trace {res['trace_summary'].get('status')} -> "
              f"{run_dir / 'hints.json'}")
        for h in res["hints"]:
            print(f"    [{h['source']}] {h['file_path']} :: {h['class_name'] + '.' if h['class_name'] else ''}{h['keyword']}")


if __name__ == "__main__":
    sys.exit(main())
