"""Command line for the scope-analysis pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from input.profile import load_profile
from static_analysis.cli import load_manifest, output_dir

from .runlog import (
    DEFAULT_STEPS,
    prepared_instances,
    render_stage0,
    run_instance,
)
from .stage0 import build_instance
from .stage1.issues import DEFAULT_ISSUE_CACHE, build_issue_cache


def cmd_stage0(args) -> int:
    manifest = load_manifest(args.instance_id, args.work)
    profile = load_profile(manifest["repo"])
    static_dir = output_dir(args.instance_id, args.outputs)
    missing = [
        static_dir / arm / "libcst_facts.json"
        for arm in ("base", "gold", "candidate")
        if not (static_dir / arm / "libcst_facts.json").exists()
    ]
    if missing:
        raise SystemExit(
            "LibCST evidence is missing. Run:\n"
            f"  python -m static_analysis.cli extract {args.instance_id} --force"
        )
    outputs = build_instance(args.instance_id, manifest, static_dir, profile)
    print(f"== {args.instance_id}")
    for arm, path in outputs.items():
        print(f"   {arm:<10} {path}")
    return 0


def _instances(args) -> list[str]:
    """Requested instance ids, checked BEFORE anything runs or is written.

    zsh passes pasted `# comments` through as arguments, so unknown names are
    refused outright instead of each becoming a failed run with a log folder.
    """
    prepared = prepared_instances(args.work)
    ids = list(dict.fromkeys(args.instance_ids))
    unknown = [i for i in ids if i not in prepared]
    if unknown:
        raise SystemExit(
            f"not prepared instance id(s): {' '.join(unknown)}\n"
            f"(nothing was run).  Prepared ids are listed by: ls {args.work}"
        )
    if args.all:
        ids += [i for i in prepared if i not in ids]
    if not ids:
        raise SystemExit("name at least one instance, or pass --all")
    return ids


def cmd_run(args) -> int:
    steps = tuple(s.strip() for s in args.steps.split(",") if s.strip())
    failed = []
    for instance_id in _instances(args):
        path, status = run_instance(
            instance_id, work=args.work, outputs=args.outputs, log_root=args.log_dir,
            steps=steps, cache=args.cache, codeql=args.codeql,
            limit=args.limit, top=args.top,
        )
        print(f"\n   log saved: {path}\n")
        if status:
            failed.append(instance_id)
    if failed:
        print(f"!! failed: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


def cmd_report(args) -> int:
    for instance_id in _instances(args):
        print(render_stage0(instance_id, args.outputs, top=args.top))
        print()
    return 0


def cmd_logs(args) -> int:
    folder = Path(args.log_dir) / args.instance_id
    logs = sorted(p for p in folder.glob("*.log") if p.name != "latest.log")
    if not logs:
        raise SystemExit(f"no saved logs in {folder} -- run: "
                         f"python -m static_analysis.cli run {args.instance_id}")
    if args.list:
        for path in logs:
            print(path)
        return 0
    chosen = folder / "latest.log" if args.which == "latest" else folder / f"{args.which}.log"
    if not chosen.exists():
        raise SystemExit(f"no log {chosen}; available: {', '.join(p.stem for p in logs)}")
    print(chosen.read_text(encoding="utf-8"), end="")
    return 0


def cmd_issues_cache(args) -> int:
    count = build_issue_cache(args.dataset, args.out)
    print(f"wrote {count} issue(s) to {args.out} "
          "(instance_id, repo, base_commit, problem_statement only)")
    return 0


def cmd_retrieve_issue(args) -> int:
    from .stage1.pipeline import run_retrieval
    from .stage1.render import render_retrieval
    from .stage1.schema import RetrievalLimits
    for instance_id in _instances(args):
        result = run_retrieval(instance_id, issues_path=args.issues,
                               limits=RetrievalLimits(max_candidates=args.max_candidates),
                               with_codeql=args.with_codeql, codeql_binary=args.codeql)
        print(render_retrieval(result["retrieval"], top=args.top,
                               firewall=result["firewall"],
                               verification=result["verification"]))
        print(f"\n   -> {result['out'] / 'retrieval.json'}\n")
    return 0


def _llm_settings(args):
    from .stage1.llm import LLMSettings
    return LLMSettings(model=args.model, reasoning_effort=args.reasoning,
                       max_tokens=args.max_tokens, force=args.force_llm)


def cmd_issue_spec(args) -> int:
    from .stage1.pipeline import run_issue_spec
    from .stage1.render import render_issue_spec
    for instance_id in _instances(args):
        result = run_issue_spec(instance_id, issues_path=args.issues,
                                settings=_llm_settings(args), force=args.refreeze)
        print(render_issue_spec(result["spec"], reused=result["reused"]))
        print(f"\n   -> {result['out'] / 'issue_spec.json'}\n")
    return 0


def cmd_ground_issue(args) -> int:
    from .stage1.pipeline import run_grounding
    for instance_id in _instances(args):
        result = run_grounding(instance_id, settings=_llm_settings(args), force=args.refreeze)
        g = result["grounding"]
        grounded = sum(1 for item in g.items if item.mappings)
        print(f"== {instance_id}   grounding {'(reused)' if result['reused'] else ''}  "
              f"{grounded}/{len(g.items)} items grounded, {len(g.rejected)} rejected answer(s)")
        print(f"   -> {result['out'] / 'issue_grounding.json'}\n")
    return 0


def cmd_expected_scope(args) -> int:
    from .stage1.pipeline import run_expected_scope
    from .stage1.render import render_expected_scope
    for instance_id in _instances(args):
        result = run_expected_scope(instance_id, issues_path=args.issues)
        print(render_expected_scope(result["scope"]))
        print(f"\n   -> {result['out'] / 'expected_scope.json'}\n")
    return 0


def cmd_stage1(args) -> int:
    """Retrieval -> issue spec -> grounding -> expected scope, with a saved log."""
    import datetime as _dt
    from contextlib import redirect_stderr, redirect_stdout

    from .runlog import _Tee
    from .stage1.pipeline import (run_expected_scope, run_grounding, run_issue_spec,
                                  run_retrieval)
    from .stage1.render import render_expected_scope, render_issue_spec, render_retrieval
    from .stage1.schema import RetrievalLimits
    failed = []
    for instance_id in _instances(args):
        folder = Path(args.log_dir) / instance_id
        folder.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = folder / f"stage1-{stamp}.log"
        status = 0
        with path.open("w", encoding="utf-8", buffering=1) as handle:
            out, err = _Tee(sys.stdout, handle), _Tee(sys.stderr, handle)
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    r = run_retrieval(instance_id, issues_path=args.issues,
                                      limits=RetrievalLimits(max_candidates=args.max_candidates),
                                      with_codeql=args.with_codeql, codeql_binary=args.codeql)
                    print(render_retrieval(r["retrieval"], top=args.top, firewall=r["firewall"],
                                           verification=r["verification"]))
                    s = run_issue_spec(instance_id, issues_path=args.issues,
                                       settings=_llm_settings(args), force=args.refreeze)
                    print("\n" + render_issue_spec(s["spec"], reused=s["reused"]))
                    g = run_grounding(instance_id, settings=_llm_settings(args),
                                      force=args.refreeze)
                    e = run_expected_scope(instance_id, issues_path=args.issues)
                    print("\n" + render_expected_scope(e["scope"], reused_grounding=g["reused"]))
                    print(f"\n   -> {e['out']}")
                except SystemExit as exc:
                    print(f"!! {exc}")
                    status = 1
                except RuntimeError as exc:
                    # Model transport problems (no key, truncated or empty answer).
                    print(f"\n!! model step failed: {exc}\n"
                          "   Retrieval and any earlier steps were saved; fix this and re-run.")
                    status = 1
                except Exception:        # noqa: BLE001 -- keep the traceback in the log
                    import traceback
                    traceback.print_exc()
                    status = 1
        import shutil
        shutil.copyfile(path, folder / "stage1_latest.log")
        print(f"\n   log saved: {path}\n")
        if status:
            failed.append(instance_id)
    return 1 if failed else 0


def cmd_stage2(args) -> int:
    """Profile each requested arm of each instance independently, with a log."""
    import datetime as _dt
    import shutil
    from contextlib import redirect_stderr, redirect_stdout

    from .runlog import _Tee
    from .stage2.pipeline import run_patch_profile
    from .stage2.render import render_profile
    arms = [args.arm] if getattr(args, "arm", None) else ["gold", "candidate"]
    failed = []
    for instance_id in _instances(args):
        folder = Path(args.log_dir) / instance_id
        folder.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        tag = "stage2" if len(arms) == 2 else f"stage2-{arms[0]}"
        path = folder / f"{tag}-{stamp}.log"
        status = 0
        with path.open("w", encoding="utf-8", buffering=1) as handle:
            out, err = _Tee(sys.stdout, handle), _Tee(sys.stderr, handle)
            with redirect_stdout(out), redirect_stderr(err):
                for arm in arms:
                    try:
                        r = run_patch_profile(instance_id, arm)
                        print(render_profile(r["profile"], arm, r["firewall"], top=args.top))
                        print(f"\n   -> {r['out']}\n")
                    except SystemExit as exc:
                        print(f"!! {instance_id} {arm}: {exc}")
                        status = 1
                    except Exception:        # noqa: BLE001 -- keep the traceback in the log
                        import traceback
                        traceback.print_exc()
                        status = 1
        shutil.copyfile(path, folder / f"{tag}_latest.log")
        print(f"   log saved: {path}\n")
        if status:
            failed.append(instance_id)
    return 1 if failed else 0


def cmd_stage3(args) -> int:
    """Summarise both patches against the issue scope, then judge alignment."""
    import datetime as _dt
    import shutil
    from contextlib import redirect_stderr, redirect_stdout

    from .runlog import _Tee
    from .stage1.llm import LLMSettings
    from .stage3.pipeline import run_alignment, run_summary
    from .stage3.render import render_alignment
    failed = []
    for instance_id in _instances(args):
        folder = Path(args.log_dir) / instance_id
        folder.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = folder / f"stage3-{stamp}.log"
        status = 0
        with path.open("w", encoding="utf-8", buffering=1) as handle:
            out, err = _Tee(sys.stdout, handle), _Tee(sys.stderr, handle)
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    for arm in ("gold", "candidate"):
                        run_summary(instance_id, arm)
                    settings = LLMSettings(model=args.model, reasoning_effort=args.reasoning,
                                           max_tokens=args.max_tokens, force=args.force_llm)
                    r = run_alignment(instance_id, mode=args.mode, settings=settings)
                    print(render_alignment(r))
                    print(f"\n   -> outputs/scope/{instance_id}/scope_alignment.json\n")
                except SystemExit as exc:
                    print(f"!! {exc}")
                    status = 1
                except RuntimeError as exc:
                    print(f"\n!! model step failed: {exc}\n"
                          "   The summaries were saved; fix this and re-run.")
                    status = 1
                except Exception:        # noqa: BLE001 -- keep the traceback in the log
                    import traceback
                    traceback.print_exc()
                    status = 1
        shutil.copyfile(path, folder / "stage3_latest.log")
        print(f"   log saved: {path}\n")
        if status:
            failed.append(instance_id)
    return 1 if failed else 0


def _add_llm_options(parser) -> None:
    from .stage1.llm import DEFAULT_MODEL
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--reasoning", default=None, help="reasoning effort, e.g. high")
    parser.add_argument("--max-tokens", type=int, default=8000, dest="max_tokens")
    parser.add_argument("--force-llm", action="store_true", dest="force_llm",
                        help="ignore the model response cache")


def cmd_batch(args) -> int:
    from .batch import run_batch
    return run_batch(args)


def add_stage0_commands(sub) -> None:
    """Add `run`, `report` and `logs` to a subparsers object.

    Shared by ``python -m static_analysis.cli`` (the documented entry point)
    and ``python -m scope_analysis.cli`` (kept as an alias), so both accept
    exactly the same options and run the same code.  The caller's top-level
    parser must define --work, --outputs and --log-dir.
    """
    run = sub.add_parser("run", help="extract + relate + diff + Stage 0 summary, saving a readable log")
    run.add_argument("instance_ids", nargs="*")
    run.add_argument("--all", action="store_true", help="every prepared instance in work/")
    run.add_argument("--steps", default=",".join(DEFAULT_STEPS),
                     help="comma-separated subset of extract,relate,diff")
    run.add_argument("--cache", default="cache", type=Path)
    run.add_argument("--codeql", default=None, help="path to the codeql binary")
    run.add_argument("--limit", type=int, default=40, help="delta rows per patch in the log")
    run.add_argument("--top", type=int, default=15, help="affected/downstream rows shown")
    run.set_defaults(func=cmd_run)

    report = sub.add_parser("report", help="print the Stage 0 summary from saved output")
    report.add_argument("instance_ids", nargs="*")
    report.add_argument("--all", action="store_true")
    report.add_argument("--top", type=int, default=15)
    report.set_defaults(func=cmd_report)

    logs = sub.add_parser("logs", help="show a saved run log")
    logs.add_argument("instance_id")
    logs.add_argument("which", nargs="?", default="latest",
                      help="'latest' (default) or a timestamp from --list")
    logs.add_argument("--list", action="store_true")
    logs.set_defaults(func=cmd_logs)


def add_log_dir_option(parser) -> None:
    parser.add_argument("--log-dir", default=Path("logs") / "scope", type=Path,
                        dest="log_dir", help="where run logs are saved (default: logs/scope)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="scope_analysis")
    parser.add_argument("--work", default="work", type=Path)
    parser.add_argument("--outputs", default="outputs", type=Path)
    add_log_dir_option(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    stage0 = sub.add_parser("stage0", help="build the repaired Stage 0 evidence")
    stage0.add_argument("instance_id")
    stage0.set_defaults(func=cmd_stage0)

    add_stage0_commands(sub)

    cache = sub.add_parser("issues-cache",
                           help="build the Stage 1 issue cache (issue text only)")
    cache.add_argument("--dataset", default=Path("cache/dataset/swe_bench_verified.jsonl"),
                       type=Path)
    cache.add_argument("--out", default=DEFAULT_ISSUE_CACHE, type=Path)
    cache.set_defaults(func=cmd_issues_cache)

    retrieve = sub.add_parser("retrieve-issue",
                              help="Stage 1: retrieve base code relevant to the issue")
    retrieve.add_argument("instance_ids", nargs="*")
    retrieve.add_argument("--all", action="store_true")
    retrieve.add_argument("--issues", default=DEFAULT_ISSUE_CACHE, type=Path)
    retrieve.add_argument("--max-candidates", type=int, default=40, dest="max_candidates")
    retrieve.add_argument("--with-codeql", action="store_true", dest="with_codeql",
                        help="add issue-seeded CodeQL callers/callees (base tree only)")
    retrieve.add_argument("--codeql", default=None, help="path to the codeql binary")
    retrieve.add_argument("--top", type=int, default=20)
    retrieve.set_defaults(func=cmd_retrieve_issue)

    spec = sub.add_parser("issue-spec",
                          help="Stage 1: issue-only specification (problem statement only)")
    spec.add_argument("instance_ids", nargs="*")
    spec.add_argument("--all", action="store_true")
    spec.add_argument("--issues", default=DEFAULT_ISSUE_CACHE, type=Path)
    spec.add_argument("--refreeze", action="store_true",
                      help="re-extract even if a current frozen spec exists")
    _add_llm_options(spec)
    spec.set_defaults(func=cmd_issue_spec)

    ground_p = sub.add_parser("ground-issue", help="Stage 1: ground the issue spec in base code")
    ground_p.add_argument("instance_ids", nargs="*")
    ground_p.add_argument("--all", action="store_true")
    ground_p.add_argument("--refreeze", action="store_true")
    _add_llm_options(ground_p)
    ground_p.set_defaults(func=cmd_ground_issue)

    scope_p = sub.add_parser("expected-scope", help="Stage 1: compile expected_scope.json")
    scope_p.add_argument("instance_ids", nargs="*")
    scope_p.add_argument("--all", action="store_true")
    scope_p.add_argument("--issues", default=DEFAULT_ISSUE_CACHE, type=Path)
    scope_p.set_defaults(func=cmd_expected_scope)

    stage1 = sub.add_parser("stage1", help="all of Stage 1, with a saved readable log")
    stage1.add_argument("instance_ids", nargs="*")
    stage1.add_argument("--all", action="store_true")
    stage1.add_argument("--issues", default=DEFAULT_ISSUE_CACHE, type=Path)
    stage1.add_argument("--refreeze", action="store_true")
    stage1.add_argument("--max-candidates", type=int, default=40, dest="max_candidates")
    stage1.add_argument("--with-codeql", action="store_true", dest="with_codeql",
                        help="add issue-seeded CodeQL callers/callees (base tree only)")
    stage1.add_argument("--codeql", default=None, help="path to the codeql binary")
    stage1.add_argument("--top", type=int, default=20)
    _add_llm_options(stage1)
    stage1.set_defaults(func=cmd_stage1)

    for name, helptext in (("stage2", "Stage 2: profile both patches independently"),
                           ("patch-profile", "Stage 2: profile one patch (--arm)")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("instance_ids", nargs="*")
        p.add_argument("--all", action="store_true")
        p.add_argument("--top", type=int, default=12)
        if name == "patch-profile":
            p.add_argument("--arm", required=True, choices=["gold", "candidate"])
        p.set_defaults(func=cmd_stage2)

    stage3 = sub.add_parser("stage3", help="Stage 3: scope alignment of gold vs candidate")
    stage3.add_argument("instance_ids", nargs="*")
    stage3.add_argument("--all", action="store_true")
    stage3.add_argument("--mode", choices=["llm", "deterministic"], default="llm",
                        help="llm: GLM judge (rule verdict saved beside it); "
                             "deterministic: rule verdict only, no model call")
    stage3.add_argument("--model", default="z-ai/glm-5.3")
    stage3.add_argument("--reasoning", default="high")
    stage3.add_argument("--max-tokens", type=int, default=65536, dest="max_tokens")
    stage3.add_argument("--force-llm", action="store_true", dest="force_llm",
                        help="ignore the model response cache")
    stage3.set_defaults(func=cmd_stage3)

    batch = sub.add_parser("batch", help="Stages 0-3 for every instance in a batch file")
    batch.add_argument("batch_file", type=Path, help="e.g. seeds/batch_01_intent.txt")
    batch.add_argument("--stages", default="0-3", help="e.g. 0-3 (default), 1-3, 2,3")
    batch.add_argument("--resume", action="store_true",
                       help="skip instance-stages this batch already finished (outputs unchanged)")
    batch.add_argument("--dry-run", action="store_true", dest="dry_run",
                       help="show what would run, run nothing")
    batch.add_argument("--cache", default="cache", type=Path)
    batch.add_argument("--codeql", default=None, help="path to the codeql binary")
    batch.add_argument("--stage1-codeql", action="store_true", dest="stage1_codeql",
                       help="also run issue-seeded CodeQL in Stage 1 retrieval (off by default)")
    batch.add_argument("--model", default="z-ai/glm-5.3")
    batch.add_argument("--reasoning", default="high")
    batch.add_argument("--max-tokens", type=int, default=65536, dest="max_tokens")
    batch.set_defaults(func=cmd_batch)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
