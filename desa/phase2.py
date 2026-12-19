"""DESA phase 2, step 1: run the validated suite on buggy / gold / candidate under our tracer (decisions 2026-12-12).

Focus set (same on all three versions, so the traces are comparable):
  the loop's focus (issue-related functions found on buggy, suite.json "focus")
  + the functions each patch changes (gold and candidate together; repo test files left out), found in one
    prep sandbox: base functions around removed / changed lines, and patched functions around added lines
    (each patch applied in turn, then undone).
Tracer settings: function mode everywhere (calls, returns, arguments, return values, exceptions, in-place changes);
inside the focus functions also line-by-line path and locals (--state-functions), objects by their stored fields
(--snapshot-functions) and data-flow links (--dataflow). Two traced runs per test and version (noise baseline),
plus one plain run (observations, for the answer keys).
Line maps: each patched version's map back to buggy line numbers (desa.patches), saved with the run.

  python -m desa.phase2 --instance-id ID [--suite PATH] [--versions buggy gold candidate] [--traced-runs 2]
Writes desa_out/phase2/<id>/<ts>/: focus.json, <version>.json (runs + line_map), traces/<version>/<test>[__2].jsonl.gz
"""
import argparse
import json
import shlex
import time
from pathlib import Path

import yaml

from desa.generate import PKG, ROOT, load_cfg, load_instance
from desa.loop import FOCUS_TOOL, is_test_file
from desa.patches import line_map, parse
from desa.runner import TOOLS_DIR, VERSIONS, apply_patch, load_suite, run_version, save, tagged, version_patch


def ranges(lines_by_file):
    out = []
    for f, nums in lines_by_file.items():
        if is_test_file(f) or not f.endswith(".py"):
            continue
        out += [{"file": f, "start": n, "end": n} for n in sorted(set(nums))]
    return out


def changed_functions(ex, patches: dict) -> dict:
    """{name: {"base": [...], "patched": [...]}} file::Qual keys of functions each patch touches."""
    from reproduction.agent import restore_repo, status_lines
    ex.write_file(f"{TOOLS_DIR}/focus_functions.py", FOCUS_TOOL.read_text(encoding="utf-8"))

    def focus(rs):
        ex.write_file(f"{TOOLS_DIR}/focus_in.json", json.dumps({"named": [], "ranges": rs}))
        r = ex.run(ex.env_prefix + f"python {TOOLS_DIR}/focus_functions.py {shlex.quote(ex.repo_dir)} "
                   f"{TOOLS_DIR}/focus_in.json", timeout=300)
        return (tagged(r["stdout"], "FOCUS:") or {}).get("focus") or []

    before = status_lines(ex)
    out = {}
    for name, patch in patches.items():
        p = parse(patch)
        base = focus(ranges({d["old_path"]: d["old_changed"] + d["old_anchor"] for d in p.values() if d["old_path"]}))
        ap = apply_patch(ex, patch)
        patched = focus(ranges({f: d["new_changed"] for f, d in p.items() if not d["deleted"]})) if ap["applied"] else []
        restore_repo(ex, before)
        out[name] = {"base": base, "patched": patched, "applied": ap["applied"]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--suite", help="default: desa_out/loop/<id>/<latest>/suite.json")
    ap.add_argument("--versions", nargs="+", default=list(VERSIONS), choices=VERSIONS)
    ap.add_argument("--traced-runs", type=int, default=2)
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    iid = a.instance_id
    inst = load_instance(cfg, iid)
    if a.suite:
        sp = Path(a.suite)
    else:
        base = ROOT / cfg["paths"]["loop_out"] / iid
        sp = base / (base / "latest.txt").read_text(encoding="utf-8").strip() / "suite.json"
    suite, sdir = load_suite(cfg, iid, sp)
    patches = {v: version_patch(cfg, iid, v, inst) for v in ("gold", "candidate")}
    out = ROOT / cfg["paths"]["phase2_out"] / iid / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)

    from code_analysis.executor import ModalExecutor
    sb = yaml.safe_load((ROOT / cfg["sandbox_from"]).read_text(encoding="utf-8"))["sandbox"]
    ex = ModalExecutor(iid, sb, inst["base_commit"])
    try:
        hist = ex.prepare_history()
        if hist.get("problems"):
            raise SystemExit(f"{iid}: git history not clean: {hist['problems']}")
        changed = changed_functions(ex, patches)
    finally:
        ex.close()
    focus = list(suite.get("focus") or [])
    for v in ("gold", "candidate"):
        for k in changed[v]["base"] + changed[v]["patched"]:
            if k not in focus:
                focus.append(k)
    names = ",".join(sorted({k.split("::", 1)[1] for k in focus}))
    meta = {"instance_id": iid, "suite": str(sp.relative_to(ROOT)) if sp.is_relative_to(ROOT) else str(sp),
            "suite_focus": suite.get("focus"), "changed": changed, "focus": focus, "state_function_names": names,
            "tracer": {"mode": "function", "state_functions": "focus", "snapshot_functions": "focus", "dataflow": True,
                       "traced_runs": a.traced_runs}, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    (out / "focus.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{iid}: focus {len(focus)} functions (suite {len(suite.get('focus') or [])}; gold changes "
          f"{len(set(changed['gold']['base'] + changed['gold']['patched']))}, candidate changes "
          f"{len(set(changed['candidate']['base'] + changed['candidate']['patched']))})", flush=True)
    for v in a.versions:
        t0 = time.time()
        res = run_version(cfg, iid, v, sdir, suite["inputs"], 1, True, inst=inst, snapshot=names,
                          state_functions=names, dataflow=True, traced_runs=a.traced_runs)
        res["line_map"] = line_map(patches.get(v))
        save(cfg, iid, v, res, out)
        ins = res.get("inputs") or {}
        trunc = sum(1 for r in ins.values() for k in r if k.startswith("traced")
                    and ((r[k].get("tracer_summary") or {}).get("status") not in (None, "completed")))
        print(f"{iid} {v}: " + (res.get("error") or f"{len(ins)} inputs, traces {sum(1 for r in ins.values() for k in r if k.startswith('traced'))}"
              f" (not completed: {trunc}), {round(time.time() - t0)}s"), flush=True)
    (out.parent / "latest.txt").write_text(out.name, encoding="utf-8")
    print(f"{iid}: done -> {out}")


if __name__ == "__main__":
    main()
