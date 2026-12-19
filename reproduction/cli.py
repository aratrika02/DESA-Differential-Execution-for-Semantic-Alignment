"""Reproducer agent: command line (SDSL root, venv on, OPENROUTER_API_KEY set).

  python -m reproduction.cli prompt --instance-id ID      first prompt + tool list (no sandbox, no LLM)
  python -m reproduction.cli run    --instance-id ID [--model M] [--out DIR]
      Modal sandbox (SWE-bench image, git history cleaned and checked), agent, check reruns.
      Writes <out>/<id>/<run>/: reproduction.json, reproduce.py (the checked script), transcript.json,
      tool_log.json, traces/; <out>/<id>/latest.txt names the newest run.
  Batch: cat ids.txt | xargs -n 1 -P 4 -I{} python -m reproduction.cli run --instance-id {}
  If the agent reports not_reproduced / environment_failure, one second attempt runs in a fresh sandbox with
  the first attempt's own summary as a note (no gold information); both runs are kept, latest.txt = attempt 2.
  python -m reproduction.cli run --instance-id ID --second-attempt-only   (attempt 2 for an existing run)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

from fault_localization.llm import OpenRouterClient, RoleConfig

from .agent import Reproducer, STRUCTURAL, RUNTIME, FINISH

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent


def load_cfg(path=None):
    return yaml.safe_load(Path(path or PKG / "config" / "default.yaml").read_text(encoding="utf-8"))


def load_instance(cfg, iid):
    with open(ROOT / cfg["paths"]["dataset"], encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row["instance_id"] == iid:
                return {k: row[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}
    sys.exit(f"{iid} not in dataset")


def save(out_root: Path, iid: str, res: dict, extra: dict) -> Path:
    base = out_root / iid
    run_id = time.strftime("%Y%m%d-%H%M%S")
    out, n = base / run_id, 1
    while out.exists():
        n += 1
        out = base / f"{run_id}-{n}"
    (out / "traces").mkdir(parents=True)
    (base / "latest.txt").write_text(out.name + "\n", encoding="utf-8")
    for cid, raw in res.pop("raw_traces").items():
        (out / "traces" / f"{cid}.jsonl").write_text(raw, encoding="utf-8")
    if res.get("script"):
        (out / "reproduce.py").write_text(res["script"], encoding="utf-8")
    (out / "transcript.json").write_text(json.dumps({"messages": res.pop("messages"), "turns": res.pop("turns")},
                                                    indent=1), encoding="utf-8")
    (out / "tool_log.json").write_text(json.dumps(res.pop("tool_log"), indent=1), encoding="utf-8")
    res.update(extra)
    (out / "reproduction.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reproduction")
    ap.add_argument("cmd", choices=["prompt", "run"])
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--config")
    ap.add_argument("--model")
    ap.add_argument("--out")
    ap.add_argument("--second-attempt-only", action="store_true",
                    help="only run attempt 2, from the latest run's own report (its status must be not_reproduced or "
                         "environment_failure)")
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    iid = a.instance_id
    inst = load_instance(cfg, iid)
    if a.cmd == "prompt":
        class _Nil:
            repo_dir = cfg["sandbox"]["repo_dir"]
        ag = Reproducer(executor=_Nil(), client=None, rc=None, cfg=cfg, instance=inst)
        print(ag.system + "\n\n" + ag.first_message())
        print("\nTOOLS:", ", ".join(t["function"]["name"] for t in STRUCTURAL + RUNTIME + [FINISH]))
        return
    mcfg = dict(cfg["model"])
    if a.model:
        mcfg["model"] = a.model
    rc = RoleConfig(**mcfg)
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    out_root = Path(a.out) if a.out else ROOT / cfg["paths"]["out"]
    retry_on = set(cfg["agent"].get("second_attempt_on") or [])
    if a.second_attempt_only:
        base = out_root / iid
        prev_run = (base / "latest.txt").read_text(encoding="utf-8").strip()
        prev = json.loads((base / prev_run / "reproduction.json").read_text(encoding="utf-8"))
        if prev.get("status") not in retry_on:
            sys.exit(f"{iid}: latest run has status {prev.get('status')}; a second attempt runs only after {sorted(retry_on)}")
        attempt(cfg, iid, inst, rc, client, mcfg, out_root, 2, prev_run, prev.get("summary") or "(no summary)")
        return
    res, out = attempt(cfg, iid, inst, rc, client, mcfg, out_root, 1, None, None)
    if res["status"] in retry_on:          # option A (owner, 2026-12-12): one fresh attempt, from its own report only
        attempt(cfg, iid, inst, rc, client, mcfg, out_root, 2, out.name, res.get("summary") or "(no summary)")


def attempt(cfg, iid, inst, rc, client, mcfg, out_root, n, prev_run, prev_summary):
    from code_analysis.executor import ModalExecutor
    ex = ModalExecutor(iid, cfg["sandbox"], inst["base_commit"])
    notes = {"sandbox_start_seconds": ex.start_seconds}
    try:
        hist = ex.prepare_history()
        notes["git_problems"] = hist["problems"]
        if hist["problems"]:
            sys.exit(f"{iid}: git history not clean, agent not started: {hist['problems']}")
        build = ex.install_tools()
        notes["index_build"] = (build["stdout"] + build["stderr"]).strip()[-300:]
        res = Reproducer(executor=ex, client=client, rc=rc, cfg=cfg, instance=inst, previous_summary=prev_summary).run()
        notes["repo_status_after"] = ex.repo_status().splitlines()[:50]
    finally:
        ex.close()
    out = save(out_root, iid, res, {"model": mcfg, "setup": notes, "attempt": n, "previous_run": prev_run,
                                    "finished_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    t = res["llm_totals"] or {}
    chk = res["checks"][-1] if res["checks"] else None
    print(f"{iid} (attempt {n}): status={res['status']} (agent: {res['agent_status']}, ended_by={res['ended_by']}), "
          f"checks {len(res['checks'])} (last: {'passed' if chk and chk['passed'] else 'failed' if chk else '-'}"
          f"{'' if not chk or chk['consistent'] else ', NOT consistent'}), retries {res['retries_used']}, "
          f"turns {res['turns_used']}/{res['max_turns']}, {res['seconds']}s, "
          f"cost=${t.get('cost_usd', 0):.4f}, providers={t.get('served_providers')} -> {out}", flush=True)
    return res, out


if __name__ == "__main__":
    main()
