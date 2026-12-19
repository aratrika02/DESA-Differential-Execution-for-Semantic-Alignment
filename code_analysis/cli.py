"""Stage 2 code analysis agent: command line (run from the SDSL root, venv on).

  python -m code_analysis.cli prompt --instance-id ID
      print the first prompt and the tool list (no sandbox, no LLM)
  python -m code_analysis.cli tool   --instance-id ID --name trace_execution --args '{"mode": "function", "script": "/tmp/repro/x.py"}'
      start the sandbox, place the reproduction scripts, call ONE tool and print the result (no LLM);
      for checking tools by hand (tracer, search, Benzi)
  python -m code_analysis.cli run    --instance-id ID [--model M] [--hints auto|none|PATH] [--max-rounds N]
      run the agent; writes <out>/<id>/: evidence.json, report_hidden.json, transcript.json, tool_log.json,
      traces/<C-id>.jsonl, run.json

Inputs: the issue (dataset file), Experiment 3's reproduction (report + scripts, replayed from the
transcript's write_file calls into /tmp/repro), Stage 1 locations (fault_loc_eval/runs/<id>/localization.json
when --hints auto), the base-commit checkout work/<id>/base (only for Benzi).
"""

from __future__ import annotations

import argparse
import json
import posixpath
import sys
import time
from pathlib import Path

import yaml

from fault_localization.llm import OpenRouterClient, RoleConfig

from .agent import CodeAnalysisAgent, STRUCTURAL, RUNTIME, EVIDENCE
from .executor import (ModalExecutor, compare_fingerprints, py_fingerprint_local, py_fingerprint_remote)

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent


def load_cfg(path):
    return yaml.safe_load(Path(path or PKG / "config" / "default.yaml").read_text(encoding="utf-8"))


def load_instance(cfg, iid):
    with open(ROOT / cfg["paths"]["dataset"], encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row["instance_id"] == iid:
                return {k: row[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}
    sys.exit(f"{iid} not in dataset")


def reproduction_dir(cfg, iid):
    for d in cfg["paths"]["reproduction_dirs"]:
        p = ROOT / d / iid
        if (p / "reproduction.json").exists():
            return p
    return None


def script_writes(rdir):
    """write_file calls of the reproduction agent, in order (as experiment-4b/part_b/rerun_reproduction.py)."""
    if rdir is None or not (rdir / "reproduction_transcript.json").exists():
        return []
    tr = json.loads((rdir / "reproduction_transcript.json").read_text(encoding="utf-8"))
    out = []
    for m in tr.get("messages", []):
        for c in m.get("tool_calls") or []:
            fn = c.get("function") or {}
            if fn.get("name") != "write_file":
                continue
            try:
                a = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                continue
            path = posixpath.normpath(str(a.get("path", "")))
            if path.startswith("/tmp/repro/"):          # Experiment 3 refused writes elsewhere
                out.append({"path": path, "content": str(a.get("content", ""))})
    return out


def load_hints(cfg, iid, spec):
    if spec == "none":
        return [], None
    p = Path(spec) if spec not in (None, "auto") else ROOT / cfg["paths"]["stage1_runs"] / iid / "localization.json"
    if not p.exists():
        return [], None
    data = json.loads(p.read_text(encoding="utf-8"))
    return [{k: b.get(k, "") for k in ("file_path", "class_name", "method_name")} for b in data.get("bug_locations", [])], str(p)


def start_benzi(cfg, iid, ex, notes):
    bc = cfg["benzi"]
    if not bc.get("enabled"):
        notes["benzi"] = "disabled in config"
        return None
    repo = ROOT / cfg["paths"]["work"] / iid / "base"
    if not repo.is_dir():
        notes["benzi"] = f"no local checkout at {repo}"
        return None
    if bc.get("require_same_files", True):
        skip = set(cfg["sandbox"].get("allowed_head_changes") or [])
        cmp = compare_fingerprints(py_fingerprint_local(str(repo), skip), py_fingerprint_remote(ex, skip))
        notes["benzi_fingerprint"] = cmp
        if not cmp["same"]:
            notes["benzi"] = "off: local checkout differs from the sandbox"
            return None
    from .benzi import BenziClient
    cmd = [c.replace("{repo}", str(repo)) for c in bc["command"]]
    cwd = (bc.get("cwd") or "").replace("{repo}", str(repo)) or None
    client = BenziClient(cmd, cwd, bc["allowlist"], bc.get("timeout_seconds", 120))
    try:
        client.start()
    except Exception as e:
        notes["benzi"] = f"off: could not start ({type(e).__name__}: {e})"
        client.close()
        return None
    notes["benzi"] = "on"
    notes["benzi_server_tools"] = client.server_tools
    notes["benzi_exposed_tools"] = sorted(client.tools)
    return client


def new_reproduction(cfg, iid):
    """The reproducer agent's newest run (repro_out/<id>/latest.txt), shaped like an Experiment 3 report so the
    agent's first message is unchanged: status, summary, and the checked script's run 1 output as the one
    verified observation of `python /tmp/repro/reproduce.py`. Returns (report or None, {path: content})."""
    base = ROOT / cfg["paths"].get("repro_out", "repro_out") / iid
    if not (base / "latest.txt").exists():
        return None, {}
    run = base / (base / "latest.txt").read_text(encoding="utf-8").strip()
    r = json.loads((run / "reproduction.json").read_text(encoding="utf-8"))
    rep = {"status": r.get("status"), "summary": r.get("summary"), "commands": [], "observations": [],
           "source": str(run.relative_to(ROOT))}
    scripts = {}
    if r.get("status") != "reproduced" or not (run / "reproduce.py").exists():
        rep["summary"] = (f"(No checked reproduction script is available: status {r.get('status')}. The summary below is "
                          f"the reproduction agent's own account and was not confirmed by a check.)\n" + (rep["summary"] or ""))
    if r.get("status") == "reproduced" and (run / "reproduce.py").exists():
        scripts["/tmp/repro/reproduce.py"] = (run / "reproduce.py").read_text(encoding="utf-8")
        out = ((r.get("checks") or [{}])[-1].get("runs") or [{}])[0].get("stdout_tail", "")
        rep["commands"] = [{"index": 0, "command": "python /tmp/repro/reproduce.py"}]
        rep["observations"] = [{"command_index": 0, "excerpt": out.strip()[-3000:], "verified": True}]
    return rep, scripts


def load_reproduction(cfg, iid):
    """(report, {path: content}) from the configured source: 'repro_out' (reproducer agent, default since
    2026-12-12) or 'exp3' (Experiment 3 / 3b reports, scripts replayed from the transcript)."""
    if cfg.get("reproduction_source", "repro_out") == "repro_out":
        return new_reproduction(cfg, iid)
    rdir = reproduction_dir(cfg, iid)
    rep = json.loads((rdir / "reproduction.json").read_text(encoding="utf-8")) if rdir else None
    scripts = {}
    for w in script_writes(rdir):
        scripts[w["path"]] = w["content"]        # later writes to the same path overwrite, as in the original run
    return rep, scripts


def prepare(cfg, iid):
    inst = load_instance(cfg, iid)
    rep, writes = load_reproduction(cfg, iid)
    ex = ModalExecutor(iid, cfg["sandbox"], inst["base_commit"])
    notes = {"sandbox_start_seconds": ex.start_seconds}
    hist = ex.prepare_history()
    notes["git_problems"] = hist["problems"]
    if hist["problems"]:
        ex.close()
        sys.exit(f"{iid}: git history not clean, agent not started: {hist['problems']}")
    build = ex.install_tools()
    notes["index_build"] = (build["stdout"] + build["stderr"]).strip()[-300:]
    scripts = []
    for wpath, content in writes.items():
        path = ex.repro_dir + wpath[len("/tmp/repro"):]
        ex.write_file(path, content)
        if path.endswith(".py") and path not in scripts:
            scripts.append(path)
    notes["reproduction_source"] = (rep or {}).get("source") or cfg.get("reproduction_source", "repro_out")
    return inst, rep, ex, scripts, notes


def main(argv=None):
    ap = argparse.ArgumentParser(prog="code_analysis")
    ap.add_argument("cmd", choices=["prompt", "tool", "run"])
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--config")
    ap.add_argument("--model")
    ap.add_argument("--hints", default="auto", help="auto | none | path to a localization.json")
    ap.add_argument("--max-rounds", type=int)
    ap.add_argument("--name")
    ap.add_argument("--args", default="{}")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    if a.max_rounds:
        cfg["agent"]["max_rounds"] = a.max_rounds
    iid = a.instance_id
    hints, hints_src = load_hints(cfg, iid, a.hints)

    if a.cmd == "prompt":
        class _Nil:
            repo_dir = "/testbed"
        rep, writes = load_reproduction(cfg, iid)
        scripts = sorted(p for p in writes if p.endswith(".py"))
        ag = CodeAnalysisAgent(executor=_Nil(), client=None, rc=None, cfg=cfg["agent"], instance=load_instance(cfg, iid),
                               reproduction=rep, scripts=scripts, hints=hints)
        print(ag.system + "\n\n" + ag.first_message())
        print("\nTOOLS:", ", ".join(t["function"]["name"] for t in STRUCTURAL + RUNTIME + EVIDENCE))
        print(f"\nhints from: {hints_src}")
        return

    inst, rep, ex, scripts, notes = prepare(cfg, iid)
    benzi = None
    try:
        benzi = start_benzi(cfg, iid, ex, notes)
        if a.cmd == "tool":
            ag = CodeAnalysisAgent(executor=ex, client=None, rc=None, cfg=cfg["agent"], instance=inst,
                                   reproduction=rep, scripts=scripts, hints=hints, benzi=benzi)
            text, cid = ag.call_tool(a.name, json.loads(a.args))
            print(json.dumps(notes, indent=1, default=str))
            print(text)
            return
        mcfg = dict(cfg["model"])
        if a.model:
            mcfg["model"] = a.model
        if not mcfg.get("model"):
            sys.exit("no agent model: set model.model in the config or pass --model")
        rc = RoleConfig(**mcfg)
        client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
        ag = CodeAnalysisAgent(executor=ex, client=client, rc=rc, cfg=cfg["agent"], instance=inst,
                               reproduction=rep, scripts=scripts, hints=hints, benzi=benzi)
        res = ag.run()
        repo_changed = ex.repo_status()
    finally:
        if benzi:
            benzi.close()
        ex.close()
    base = (Path(a.out) if a.out else ROOT / cfg["paths"]["out"]) / iid
    run_id = time.strftime("%Y%m%d-%H%M%S")            # one folder per run; nothing is overwritten
    out = base / run_id
    n = 1
    while out.exists():
        n += 1
        out = base / f"{run_id}-{n}"
    (out / "traces").mkdir(parents=True)
    (base / "latest.txt").write_text(out.name + "\n", encoding="utf-8")
    for cid, raw in res.pop("raw_traces").items():
        (out / "traces" / f"{cid}.jsonl").write_text(raw, encoding="utf-8")
    (out / "evidence.json").write_text(json.dumps({"instance_id": iid, "evidence": res["evidence"]}, indent=2), encoding="utf-8")
    (out / "report_hidden.json").write_text(json.dumps({"instance_id": iid, "report": res["report_hidden"],
                                                        "note": "agent's own conclusions; not for the spec writer"},
                                                       indent=2), encoding="utf-8")
    (out / "transcript.json").write_text(json.dumps({"messages": res.pop("messages"), "turns": res["turns"]},
                                                    indent=1), encoding="utf-8")
    (out / "tool_log.json").write_text(json.dumps(res["tool_log"], indent=1), encoding="utf-8")
    run = {k: v for k, v in res.items() if k not in ("evidence", "report_hidden", "tool_log", "turns")}
    run.update({"model": mcfg, "hints": hints, "hints_from": hints_src, "scripts": scripts, "setup": notes,
                "repo_changed_files": repo_changed.splitlines()[:50], "finished_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    (out / "run.json").write_text(json.dumps(run, indent=2, default=str), encoding="utf-8")
    t = res["llm_totals"]
    roles = [e["role"] for e in res["evidence"]]
    tools_used = sorted({x["tool"] for x in res["tool_log"]})
    n_benzi = sum(1 for x in res["tool_log"] if x["tool"] in set(res.get("benzi_tools") or []))
    n_tool_ev = sum(1 for e in res["evidence"] if e.get("source") == "tool" or "result_id" in e)
    print(f"{iid}: ended_by={res['ended_by']}{' (forced)' if res.get('forced_finish') else ''}, "
          f"rounds {res['rounds_used']}/{res['max_rounds']}, "
          f"evidence {len(roles)} (diagnostic {roles.count('diagnostic')}, specification {roles.count('specification')}), "
          f"from tool results {n_tool_ev} (simulated {sum(1 for e in res['evidence'] if e.get('exercises') == 'simulated_logic')}), tool calls {len(res['tool_log'])} (traces {len(res['traces'])}, "
          f"benzi {n_benzi}), benzi={notes.get('benzi')}, providers={t.get('served_providers')}, "
          f"cost=${t['cost_usd']:.4f}, {res['seconds']}s -> {out}")


if __name__ == "__main__":
    main()
