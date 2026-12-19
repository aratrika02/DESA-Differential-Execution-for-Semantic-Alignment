"""DESA step 2: three-version runner.

For each version (buggy / gold / candidate): a FRESH Modal sandbox from the SWE-bench image, git history
cleaned and checked (as Stage 2), then `git apply` (fallback: `patch --batch --fuzz=5`, as the SWE-bench harness) of the gold patch (dataset) or the candidate patch
(OpenHands logs, minus new files at the repo root). The same suite inputs (desa_out/inputs/<id>/suite.json)
are copied to /tmp/desa_inputs and run from there, PYTHONHASHSEED=0, repo first on PYTHONPATH, each in a fresh
process, `repeat` times. With --trace, each input is also run under our tracer (function mode) and the trace
is saved (gzip). Tracer options passed on: --snapshot / --snapshot-functions (objects by stored fields),
--state-functions (line-by-line locals inside these functions), --dataflow (which line set each local a line
uses; needs --state-functions). Object / list arguments changed in place show as "args_changed" on returns.

  python -m desa.runner --instance-id ID [--versions buggy gold candidate] [--repeat 1] [--trace]
                        [--inputs T1,R_repro3] [--suite PATH] [--snapshot [--snapshot-functions f,C.g]]
                        [--state-functions f,C.g [--dataflow]]
Writes desa_out/runs/<id>/<version>.json and desa_out/runs/<id>/traces/<version>/<input>.jsonl.gz
"""
import argparse
import base64
import gzip
import json
import posixpath
import re
import shlex
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

import yaml

from fault_localization.compare import drop_root_new_files
from desa.generate import ROOT, load_cfg, load_instance

PKG = Path(__file__).resolve().parent
TRACER = ROOT / "code_analysis" / "sandbox_tools" / "tracer.py"
OBS_HELPER = PKG / "sandbox_tools" / "desa_obs.py"
TOOLS_DIR, INPUTS_DIR, TRACE_DIR = "/tmp/desa_tools", "/tmp/desa_inputs", "/tmp/desa_trace"
VERSIONS = ("buggy", "gold", "candidate")


def sandbox_path(x: dict) -> str:
    """Reproduction scripts go back to /tmp/repro (where Exp 3 ran them, in case they refer to it);
    generated tests to /tmp/desa_inputs/tests."""
    if x["file"].startswith("repro/"):
        return posixpath.join("/tmp/repro", x["file"][len("repro/"):])
    return posixpath.join(INPUTS_DIR, x["file"])


def tagged(text, tag):
    for line in reversed(text.splitlines()):
        if line.startswith(tag):
            try:
                return json.loads(line[len(tag):])
            except ValueError:
                return {"unparsed": line[:300]}
    return None


def version_patch(cfg, iid, version, inst=None) -> Optional[str]:
    if version == "buggy":
        return None
    if version == "gold":
        return (inst or load_instance(cfg, iid))["patch"]
    p = ROOT / cfg["paths"]["candidate_logs"] / iid / "patch.diff"
    extra = cfg["paths"].get("candidate_patches_extra") or []
    for d in ([extra] if isinstance(extra, str) else extra):   # same OpenHands run, other copies (in order)
        if p.exists():
            break
        p = ROOT / d / iid / "patch.diff"
    if not p.exists():
        raise SystemExit(f"no candidate patch for {iid}")
    return drop_root_new_files(p.read_text(encoding="utf-8"))


def changed_files(patch: str) -> List[str]:
    return sorted({m.group(1) for m in re.finditer(r"^\+\+\+ b/(\S+)", patch, re.M)})


def apply_patch(ex, patch: str) -> dict:
    path = "/tmp/desa_patch.diff"
    ex.write_file(path, patch)
    chk = ex.run(f"cd {ex.repo_dir} && git apply --check -v {path} 2>&1", timeout=120)
    if chk["exit_code"] == 0:
        r = ex.run(f"cd {ex.repo_dir} && git apply {path} 2>&1 && git status --porcelain", timeout=120)
        return {"applied": r["exit_code"] == 0, "method": "git apply", "status": r["stdout"][-2000:],
                "files": changed_files(patch)}
    git_err = (chk["stdout"] + chk["stderr"])[-2000:]
    # Same fallback as the SWE-bench harness (git apply fails, e.g. "corrupt patch" on a wrong hunk count).
    # --no-backup-if-mismatch: no .orig files left in the repo.
    cmd = f"patch --batch --fuzz=5 -p1 --no-backup-if-mismatch -i {path}"
    dry = ex.run(f"cd {ex.repo_dir} && {cmd} --dry-run 2>&1", timeout=120)
    if dry["exit_code"] != 0:
        return {"applied": False, "error": git_err, "patch_error": (dry["stdout"] + dry["stderr"])[-2000:]}
    r = ex.run(f"cd {ex.repo_dir} && {cmd} 2>&1 && git status --porcelain", timeout=120)
    return {"applied": r["exit_code"] == 0, "method": "patch --fuzz=5", "git_error": git_err,
            "status": r["stdout"][-2000:], "files": changed_files(patch)}


def setup(ex, suite_dir: Path, inputs: List[dict]):
    ex.write_file(f"{TOOLS_DIR}/tracer.py", TRACER.read_text(encoding="utf-8"))
    ex.write_file(f"{TOOLS_DIR}/desa_obs.py", OBS_HELPER.read_text(encoding="utf-8"))
    ex.run(f"mkdir -p {INPUTS_DIR} {TRACE_DIR} /tmp/repro")
    for x in inputs:
        ex.write_file(sandbox_path(x), (suite_dir / x["file"]).read_text(encoding="utf-8"))
    r = ex.run(ex.env_prefix + "python -c 'import sys; print(\"%d.%d\" % sys.version_info[:2])'")
    return r["stdout"].strip().splitlines()[-1] if r["stdout"].strip() else None


def run_input(ex, x: dict, timeout: int, traced: bool, max_events: int, snapshot: Optional[str] = None,
              state_functions: str = "", dataflow: bool = False) -> dict:
    """snapshot: None = no snapshots; "" = snapshot in every traced function; "f,Class.g" = only there.
    state_functions: comma list (tracer --state-functions); dataflow: tracer --dataflow (needs state_functions)."""
    script = sandbox_path(x)
    cwd = posixpath.dirname(script)
    env = f"PYTHONHASHSEED=0 PYTHONPATH={ex.repo_dir}:{TOOLS_DIR}"
    if traced:
        out = f"{TRACE_DIR}/{x['id']}.jsonl"
        snap = ""
        if snapshot is not None:
            snap = " --snapshot" + (f" --snapshot-functions {shlex.quote(snapshot)}" if snapshot else "")
        if state_functions:
            snap += f" --state-functions {shlex.quote(state_functions)}" + (" --dataflow" if dataflow else "")
        cmd = (f"python {TOOLS_DIR}/tracer.py --mode function --root {ex.repo_dir} --out {out} "
               f"--max-events {max_events} --timeout {timeout}{snap} --script {script}")
    else:
        cmd = f"python {script}"
    t0 = time.time()
    r = ex.run(ex.env_prefix + f"cd {cwd} && {env} timeout {timeout} {cmd}", timeout=timeout + 60)
    res = {"exit_code": r["exit_code"], "timed_out": r["exit_code"] == 124, "seconds": round(time.time() - t0, 1),
           "stdout": r["stdout"][-20000:], "stderr": r["stderr"][-5000:],
           "observations": tagged(r["stdout"], "DESA_RESULT:")}
    if traced:
        res["tracer_summary"] = tagged(r["stdout"], "TRACE_SUMMARY:")
        b = ex.run(f"gzip -c {out} 2>/dev/null | base64 -w0", timeout=300)
        res["trace_gz_b64"] = b["stdout"].strip() if b["exit_code"] == 0 else None
    return res


def run_version(cfg, iid, version, suite_dir: Path, inputs: List[dict], repeat: int, traced: bool,
                make_executor: Optional[Callable] = None, inst=None, snapshot: Optional[str] = None,
                state_functions: str = "", dataflow: bool = False, traced_runs: int = 1,
                patch_text: Optional[str] = None) -> dict:
    """traced_runs: traced runs per input (rec["traced"], rec["traced_2"], ...): a second one shows trace noise.
    patch_text: apply this patch instead of the version's own (desa.voter_check: other agents' patches)."""
    inst = inst or load_instance(cfg, iid)
    rcfg = cfg["runner"]
    if make_executor is None:
        from code_analysis.executor import ModalExecutor
        sb = yaml.safe_load((ROOT / cfg["sandbox_from"]).read_text(encoding="utf-8"))["sandbox"]
        make_executor = lambda: ModalExecutor(iid, sb, inst["base_commit"])
    ex = make_executor()
    t0 = time.time()
    try:
        hist = ex.prepare_history()
        if hist.get("problems"):
            return {"version": version, "error": f"git history not clean: {hist['problems']}"}
        res = {"version": version, "instance_id": iid}
        patch = patch_text if patch_text is not None else version_patch(cfg, iid, version, inst)
        if patch is not None:
            res["patch"] = apply_patch(ex, patch)
            if not res["patch"]["applied"]:
                res["error"] = "patch did not apply"
                return res
        res["python"] = setup(ex, suite_dir, inputs)
        res["inputs"] = {}
        for x in inputs:
            runs = [run_input(ex, x, rcfg["timeout"], False, rcfg["max_trace_events"]) for _ in range(repeat)]
            rec = {"runs": runs}
            if traced:
                for k in range(1, max(1, traced_runs) + 1):
                    rec["traced" if k == 1 else f"traced_{k}"] = run_input(
                        ex, x, rcfg["timeout"], True, rcfg["max_trace_events"], snapshot, state_functions, dataflow)
            res["inputs"][x["id"]] = rec
        res["seconds"] = round(time.time() - t0, 1)
        return res
    finally:
        ex.close()


def save(cfg, iid, version, res, out: Optional[Path] = None) -> Path:
    """Traces go to <out>/traces/<version>/<input>.jsonl.gz (traced_k: <input>__k.jsonl.gz)."""
    out = out or ROOT / cfg["paths"]["runs"] / iid
    tdir = out / "traces" / version
    for xid, rec in (res.get("inputs") or {}).items():
        for key in [k for k in rec if k == "traced" or k.startswith("traced_")]:
            tr = rec.get(key) or {}
            b64 = tr.pop("trace_gz_b64", None)
            if b64:
                tdir.mkdir(parents=True, exist_ok=True)
                name = f"{xid}.jsonl.gz" if key == "traced" else f"{xid}__{key.split('_', 1)[1]}.jsonl.gz"
                (tdir / name).write_bytes(base64.b64decode(b64))
                p = tdir / name
                tr["trace_file"] = str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{version}.json"
    p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return p


def load_suite(cfg, iid, path=None):
    p = Path(path) if path else ROOT / cfg["paths"]["inputs"] / iid / "suite.json"
    return json.loads(p.read_text(encoding="utf-8")), p.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--versions", nargs="+", default=list(VERSIONS), choices=VERSIONS)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--snapshot", action="store_true", help="with --trace: record objects by their stored fields")
    ap.add_argument("--snapshot-functions", default="",
                    help="with --snapshot: only in these functions (comma list, 'f' or 'Class.f'); default all")
    ap.add_argument("--state-functions", default="",
                    help="with --trace: also record local variables line by line inside these functions")
    ap.add_argument("--dataflow", action="store_true",
                    help="with --state-functions: link each local a line reads to the line that set it")
    ap.add_argument("--inputs", help="comma list of input ids (default: all in the suite)")
    ap.add_argument("--suite", help="suite.json (default: desa_out/inputs/<id>/suite.json)")
    ap.add_argument("--config")
    a = ap.parse_args()
    if a.dataflow and not a.state_functions:
        ap.error("--dataflow needs --state-functions")
    if (a.state_functions or a.snapshot) and not a.trace:
        ap.error("--snapshot / --state-functions need --trace")
    cfg = load_cfg(a.config)
    suite, sdir = load_suite(cfg, a.instance_id, a.suite)
    inputs = suite["inputs"]
    if a.inputs:
        want = set(a.inputs.split(","))
        inputs = [x for x in inputs if x["id"] in want]
    for v in a.versions:
        res = run_version(cfg, a.instance_id, v, sdir, inputs, a.repeat, a.trace,
                          snapshot=(a.snapshot_functions if a.snapshot else None),
                          state_functions=a.state_functions, dataflow=a.dataflow)
        p = save(cfg, a.instance_id, v, res)
        ok = sum(1 for r in (res.get("inputs") or {}).values() if r["runs"][0]["observations"] is not None)
        print(f"{a.instance_id} {v}: " + (res.get("error") or f"{len(res.get('inputs') or {})} inputs, "
              f"{ok} with observations, python {res.get('python')}, {res.get('seconds')}s") + f" -> {p}")


if __name__ == "__main__":
    main()
