"""Command line.

  python -m fault_localization.cli graph  --instance-id ID | --repo PATH
      build the CodeGraph only (no LLM): node/edge counts, build time, files that failed to parse
  python -m fault_localization.cli prompt --instance-id ID [--repo PATH] [--issue-file F]
      print the first searcher prompt (no LLM)
  python -m fault_localization.cli run    --instance-id ID [--repo PATH] [--issue-file F]
                                          [--searcher-model M] [--scorer-model M] [--hints F] [--out DIR]
      run the agent; writes <out>/<id>/localization.json and trajectory.jsonl (default out: fault_loc_eval/runs)

--instance-id reads the issue from cache/dataset/swe_bench_verified.jsonl and uses work/<id>/base as
the repository unless --repo is given. Run from the SDSL root, with OPENROUTER_API_KEY set for `run`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

from .agent import Localizer
from .codegraph import CodeGraph
from .llm import OpenRouterClient, RoleConfig

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent


def load_cfg(path: str | None) -> dict:
    return yaml.safe_load(Path(path or PKG / "config" / "default.yaml").read_text(encoding="utf-8"))


def find_issue(cfg: dict, args) -> tuple[str, str]:
    if args.issue_file:
        return args.instance_id or Path(args.issue_file).stem, Path(args.issue_file).read_text(encoding="utf-8")
    if not args.instance_id:
        sys.exit("give --instance-id or --issue-file")
    ds = ROOT / cfg["paths"]["dataset"]
    with open(ds, encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row["instance_id"] == args.instance_id:
                return args.instance_id, row["problem_statement"]
    sys.exit(f"{args.instance_id} not in {ds}")


def find_repo(cfg: dict, args) -> str:
    if args.repo:
        return args.repo
    p = ROOT / cfg["paths"]["work"] / args.instance_id / "base"
    if not p.is_dir():
        sys.exit(f"no checkout at {p}; pass --repo")
    return str(p)


def role(cfg: dict, name: str, override: str | None) -> RoleConfig:
    d = dict(cfg["models"][name])
    if override:
        d["model"] = override
    if not d.get("model"):
        sys.exit(f"no {name} model: set models.{name}.model in the config or pass --{name}-model")
    return RoleConfig(**d)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="fault_localization")
    ap.add_argument("cmd", choices=["graph", "prompt", "run"])
    ap.add_argument("--instance-id")
    ap.add_argument("--repo")
    ap.add_argument("--issue-file")
    ap.add_argument("--config")
    ap.add_argument("--searcher-model")
    ap.add_argument("--scorer-model")
    ap.add_argument("--hints", help="JSON list of {keyword, file_path, class_name} (e.g. from the tracer), or "
                    "'repro' for repro_out/<id>/<latest run>/hints.json (reproduction.hints)")
    ap.add_argument("--out", default="fault_loc_eval/runs")
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)

    if a.cmd == "graph":
        repo = a.repo or find_repo(cfg, a)
        t0 = time.time()
        g = CodeGraph(repo, cfg["exclude"])
        print(json.dumps({"repo": repo, "seconds": round(time.time() - t0, 1), **g.stats()}, indent=2))
        return

    iid, issue = find_issue(cfg, a)
    repo = find_repo(cfg, a)
    hints_from = a.hints
    if a.hints == "repro":                # reproduction hints: repro_out/<id>/<latest run>/hints.json
        base = ROOT / "repro_out" / a.instance_id
        p = base / (base / "latest.txt").read_text().strip() / "hints.json" if (base / "latest.txt").exists() else None
        if p is None or not p.exists():   # no checked reproduction (e.g. 10554): run without hints, recorded
            print(f"{a.instance_id}: no reproduction hints; running WITHOUT hints", flush=True)
            a.hints, hints_from = None, "repro: none available"
        else:
            a.hints, hints_from = str(p), str(p.relative_to(ROOT))
    hints = json.loads(Path(a.hints).read_text()) if a.hints else None

    if a.cmd == "prompt":
        cfg["models"]["searcher"]["model"] = cfg["models"]["searcher"]["model"] or "unset"
        cfg["models"]["scorer"]["model"] = cfg["models"]["scorer"]["model"] or "unset"
        loc = Localizer(repo_path=repo, problem_statement=issue, cfg=cfg, client=None,
                        searcher_rc=RoleConfig(**cfg["models"]["searcher"]),
                        scorer_rc=RoleConfig(**cfg["models"]["scorer"]), hints=hints)
        for m in loc._messages("first"):
            print(f"----- {m['role']} -----\n{m['content']}\n")
        return

    srch = role(cfg, "searcher", a.searcher_model)
    scor = role(cfg, "scorer", a.scorer_model or (a.searcher_model if not cfg["models"]["scorer"]["model"] else None))
    out = ROOT / a.out / iid if not Path(a.out).is_absolute() else Path(a.out) / iid
    out.mkdir(parents=True, exist_ok=True)
    traj = out / "trajectory.jsonl"
    if traj.exists():
        traj.unlink()
    api = cfg.get("api") or {}
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"],
                              max_attempts=api.get("max_attempts", 7),
                              backoff_base_seconds=api.get("backoff_base_seconds", 5),
                              backoff_cap_seconds=api.get("backoff_cap_seconds", 120))
    loc = Localizer(repo_path=repo, problem_statement=issue, cfg=cfg, client=client,
                    searcher_rc=srch, scorer_rc=scor, hints=hints, log_path=traj)
    result = loc.run()
    result = {"instance_id": iid, "repo": repo, "searcher": srch.__dict__, "scorer": scor.__dict__,
              "config": cfg["search"], "hints_from": hints_from, "hints": hints, **result}
    (out / "localization.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    t = result["llm_totals"]
    print(f"{iid}: {len(result['bug_locations'])} locations ({result['bug_locations_source']}), "
          f"stop={result['stop_reason']}, steps={result['explore_steps']}, calls={t['calls']} "
          f"({t['cached_calls']} cached), retries={t['retries']} ({t['seconds_waiting']:.0f}s waiting), "
          f"scores failed={result['scores']['failed']}/{result['scores']['total']}, "
          f"cost=${t['cost_usd']:.4f}, {result['seconds']}s -> {out}")


if __name__ == "__main__":
    main()
