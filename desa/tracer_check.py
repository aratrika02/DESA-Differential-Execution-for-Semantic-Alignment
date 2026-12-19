"""DESA step 1: tracer check. Compare our tracer (code_analysis/sandbox_tools/tracer.py) with ExplainBench's
py-tracer (third_party/py-tracer) on Exp 3 reproduction scripts, on the UNPATCHED repo only (no gold, no
candidate here).

Per instance (Modal sandbox, SWE-bench image, history cleaned as in Stage 2) and per reproduction script,
four runs in fresh processes, same cwd (/tmp/repro), PYTHONHASHSEED=0, repo first on PYTHONPATH:
  plain          no tracer
  plain_repeat   no tracer again (noise between identical runs)
  ours           our tracer, function mode (calls, args, returns, exceptions; safe values)
  ours_snapshot  our tracer with --snapshot everywhere (objects by their stored fields; depth 2): the
                 strictest check that recording never runs the program's code
  pytracer_focus py-tracer limited to the Stage 1 hint functions + their direct callers, found in OUR trace
                 of the same script (patch-blind); this is how ExplainBench uses it (preliminary pass first)
  pytracer_full  py-tracer on everything (calls + every line, with serialized locals), capped by --timeout
                 (jsonpickle chosen by Python version)
A probe (sandbox_tools/sitecustomize.py) counts Django SQL executions and QuerySet evaluations in every run.

Questions answered per run:
  runs?             status / crash / timeout / import error (py-tracer on Python 3.6 needs jsonpickle 2.x)
  changes program?  stdout + exit code vs plain (addresses normalised); extra SQL / QuerySet evaluations
  cost              seconds, trace size, events
  focus vs full     what py-tracer full adds over focus: full-trace events / functions / values / exceptions on
                    the focus functions, below them (callees) and elsewhere; and whether both modes recorded the
                    same calls, arguments, returns and line states for the focus functions
  state captured    share of recorded argument / return values that are opaque (type only) vs informative;
                    a sample of the first call's arguments for the Stage 1 hint functions (patch-blind)

  python -m desa.tracer_check --ids django__django-14434 ... [--max-scripts 1] [--timeout 300]
Results: desa_out/tracer_check/<id>.json and summary.json (+ table printed).
"""
import argparse
import io
import json
import posixpath
import re
import time
import zipfile
from pathlib import Path

from code_analysis.cli import ROOT, load_cfg, prepare

PKG = Path(__file__).resolve().parent
TOOLS = PKG / "sandbox_tools"
PYTRACER_SRC = ROOT / "third_party" / "py-tracer" / "tracer"
WHEELS = ROOT / "cache" / "desa" / "wheels"
SP = "/tmp/sdsl_tools/desa/site-packages"          # "site-packages" in the path: py-tracer skips it
ADDR = re.compile(r"0x[0-9a-fA-F]+")
ONLY_OURS = False


def jsonpickle_wheel(py):
    major, minor = py
    v = "4.1.1" if (major, minor) >= (3, 8) else ("3.4.2" if (major, minor) >= (3, 7) else "2.2.0")
    w = sorted(WHEELS.glob(f"jsonpickle-{v}-*.whl"))
    if not w:
        raise SystemExit(f"missing wheel jsonpickle {v} in {WHEELS}")
    return v, w[0]


def upload(ex, py):
    """py-tracer + matching jsonpickle (pure Python, as files) + probe + runners into SP."""
    n = 0
    for f in sorted(PYTRACER_SRC.rglob("*.py")):
        ex.write_file(posixpath.join(SP, "tracer", f.relative_to(PYTRACER_SRC).as_posix()),
                      f.read_text(encoding="utf-8"))
        n += 1
    v, whl = jsonpickle_wheel(py)
    with zipfile.ZipFile(whl) as z:
        for name in z.namelist():
            if name.startswith("jsonpickle/") and name.endswith(".py"):
                ex.write_file(posixpath.join(SP, name), z.read(name).decode("utf-8"))
                n += 1
    for name in ("sitecustomize.py", "run_pytracer.py", "trace_stats.py", "focus_set.py", "compare_focus_full.py"):
        ex.write_file(posixpath.join(SP, name), (TOOLS / name).read_text(encoding="utf-8"))
        n += 1
    return v, n


def python_version(ex):
    r = ex.run(ex.env_prefix + "python -c 'import sys; print(\"%d %d\" % sys.version_info[:2])'")
    a, b = r["stdout"].strip().split()[-2:]
    return int(a), int(b)


def env_sitecustomize(ex):
    r = ex.run(ex.env_prefix + "python -c 'import sitecustomize, sys; print(sitecustomize.__file__)' 2>/dev/null")
    return r["stdout"].strip() or None


def cited_scripts(rep, scripts, max_n):
    """Scripts the reproduction report cites as evidence (in order), else the last written one."""
    out = []
    if rep:
        cited = {o["command_index"] for o in rep.get("observations", []) if o.get("verified")}
        for c in rep.get("commands", []):
            if c["index"] not in cited:
                continue
            for m in re.finditer(r"python3?\s+(\S+\.py)", c["command"]):
                p = m.group(1)
                p = p if p.startswith("/") else posixpath.join("/tmp/repro", p)
                if p in scripts and p not in out:
                    out.append(p)
    if not out and scripts:
        out = [scripts[-1]]
    return out[:max_n]


def clean_stdout(s):
    lines = [l for l in s.splitlines() if not l.startswith(("TRACE_SUMMARY:", "PYTRACER_SUMMARY:"))]
    while lines and not lines[-1].strip():
        lines.pop()
    return ADDR.sub("0xADDR", "\n".join(l.rstrip() for l in lines))


def tagged(text, tag):
    for line in reversed(text.splitlines()):
        if line.startswith(tag):
            try:
                return json.loads(line[len(tag):])
            except ValueError:
                return {"unparsed": line[:300]}
    return None


def run_variant(ex, variant, script, k, timeout):
    env = f"PYTHONHASHSEED=0 PYTHONPATH={ex.repo_dir}:{SP}"
    out = None
    if variant.startswith("plain"):
        cmd = f"python {script}"
    elif variant in ("ours", "ours_snapshot"):
        out = f"{ex.trace_dir}/desa_{variant}_{k}.jsonl"
        snap = " --snapshot --snapshot-depth 2" if variant == "ours_snapshot" else ""
        cmd = (f"python {ex.tools_dir}/tracer.py --mode function --root {ex.repo_dir} --out {out} "
               f"--max-events 200000 --timeout {timeout}{snap} --script {script}")
    elif variant == "pytracer_focus":
        out = f"{ex.trace_dir}/desa_pytf_{k}.jsonl"
        env += f" DESA_ALLOWED={ex.trace_dir}/desa_focus_{k}.json"     # before `timeout` (was a bug: after it)
        cmd = f"python {SP}/run_pytracer.py {out} {script}"
    else:
        out = f"{ex.trace_dir}/desa_pyt_{k}.jsonl"
        cmd = f"python {SP}/run_pytracer.py {out} {script}"
    t0 = time.time()
    r = ex.run(ex.env_prefix + f"cd /tmp/repro && {env} timeout {timeout} {cmd}", timeout=timeout + 60)
    secs = round(time.time() - t0, 1)
    res = {"variant": variant, "exit_code": r["exit_code"], "seconds": secs,
           "timed_out": r["exit_code"] == 124, "stdout_clean": clean_stdout(r["stdout"]),
           "stderr_tail": r["stderr"][-1500:], "probe": tagged(r["stderr"], "DESA_PROBE:"),
           "serialization_warnings": r["stderr"].count("is non-serializable")}
    if variant in ("ours", "ours_snapshot"):
        res["tracer_summary"] = {k2: v for k2, v in (tagged(r["stdout"], "TRACE_SUMMARY:") or {}).items()
                                 if k2 in ("status", "exit_code", "events", "truncated", "seconds",
                                           "uncaught_exception", "functions_called_total",
                                           "functions_called_during_imports_total")}
    if variant.startswith("pytracer"):
        res["tracer_summary"] = tagged(r["stdout"], "PYTRACER_SUMMARY:")
    if out:
        s = ex.run(f"wc -c < {out} 2>/dev/null; wc -l < {out} 2>/dev/null")
        nums = [x for x in s["stdout"].split() if x.isdigit()]
        res["trace_bytes"], res["trace_lines"] = (int(nums[0]), int(nums[1])) if len(nums) == 2 else (0, 0)
        res["trace_file"] = out
    return res


def stats(ex, kind, path, wanted):
    r = ex.run(f"{ex.tools_python} {SP}/trace_stats.py {kind} {path} {','.join(wanted)}", timeout=900)
    return tagged(r["stdout"], "STATS:") or {"error": (r["stdout"] + r["stderr"])[-1500:]}


def focus_vs_full(ex, runs, k):
    """What py-tracer full mode adds over focused mode (sandbox_tools/compare_focus_full.py). Needs both traces;
    py-tracer writes its trace only when the script ends, so a run stopped by the timeout leaves none."""
    if ONLY_OURS:
        return None
    f, u = runs.get("pytracer_focus"), runs.get("pytracer_full")
    why = []
    for name, r in (("pytracer_focus", f), ("pytracer_full", u)):
        if r is None:
            why.append(f"{name} not run")
        elif not r.get("trace_bytes"):
            why.append(f"{name}: no trace" + (" (timed out)" if r.get("timed_out") else ""))
    if not why and u.get("outcome") != runs["plain"].get("outcome"):
        why.append(f"pytracer_full changed the program's outcome ({u.get('outcome')} vs plain "
                   f"{runs['plain'].get('outcome')}): its trace is not comparable")
    if why:
        return {"skipped": "; ".join(why)}
    r = ex.run(f"{ex.tools_python} {SP}/compare_focus_full.py {f['trace_file']} {u['trace_file']} "
               f"{ex.trace_dir}/desa_focus_{k}.json", timeout=900)
    return tagged(r["stdout"], "COMPARE:") or {"error": (r["stdout"] + r["stderr"])[-1500:]}


def ff_line(ff):
    if not ff:
        return ""
    if "skipped" in ff or "error" in ff:
        return f"\n    focus vs full: skipped ({ff.get('skipped') or ff.get('error', '')[:200]})"
    g, a = ff["regions"], ff["agreement"]
    exc = {r: sum(g[r]["exceptions"].values()) for r in g}
    return (f"\n    focus vs full: full trace events: on focus functions {g['focus']['events']}, "
            f"below them {g['below_focus']['events']} ({g['below_focus']['functions_count']} fns), "
            f"elsewhere {g['outside']['events']} ({g['outside']['functions_count']} fns); "
            f"exceptions focus/below/elsewhere {exc['focus']}/{exc['below_focus']}/{exc['outside']}"
            f"\n                   on focus functions: calls focus {a['calls_focus']} vs full {a['calls_full']}, "
            f"same args {a['same_args']}, same return {a['same_return']}, same lines {a['same_lines']} "
            f"(of {a['calls_compared']}); focus fns recorded {ff['focus_functions_in_focus_trace']}/{ff['focus_list']}")


def hint_suffixes(iid):
    p = ROOT / "fault_loc_eval" / "runs" / iid / "localization.json"
    if not p.exists():
        return []
    out = []
    for b in json.loads(p.read_text(encoding="utf-8")).get("bug_locations", []):
        m, c = b.get("method_name") or "", b.get("class_name") or ""
        if m:
            out.append(f"{c}.{m}" if c else m)
    return out


LAST_EXC = re.compile(r"^(\w+(?:\.\w+)*(?:Error|Exception|Exit|Interrupt|Warning|Configured))\b", re.M)


def outcome(r):
    """Comparable program outcome: exit code plus, for an uncaught exception, its type (2026-12-11: exit code
    alone let a different crash with the same code pass as 'ok', 12663). Plain runs: exit code + last
    exception line in stderr; traced runs: the tracer's own report (the tracer process itself exits 0)."""
    if r.get("timed_out"):
        return "timeout"
    ts = r.get("tracer_summary")
    if r["variant"].startswith("plain") or ts is None:
        if r["exit_code"] == 0:
            return "exit0"
        m = LAST_EXC.findall(r.get("stderr_tail") or "")
        return f"exit{r['exit_code']}:{m[-1].split('.')[-1] if m else '?'}"
    st = ts.get("status")
    if st == "import_error":
        return "import_error"
    if st == "completed":
        return "exit0"
    if st == "exited":
        return f"exit{ts.get('exit_code')}"
    exc = (ts.get("error") or (ts.get("uncaught_exception") or {}).get("type") or "?")
    return "exit1:" + str(exc).split(":")[0].split(".")[-1]


def check_instance(cfg, iid, max_scripts, timeout):
    inst, rep, ex, scripts, notes = prepare(cfg, iid)
    try:
        py = python_version(ex)
        result = {"instance_id": iid, "python": "%d.%d" % py, "env_sitecustomize": env_sitecustomize(ex)}
        result["jsonpickle"], result["files_uploaded"] = upload(ex, py)
        wanted = hint_suffixes(iid)
        result["hint_functions"] = wanted
        result["scripts"] = []
        for k, script in enumerate(cited_scripts(rep, scripts, max_scripts)):
            runs = {}
            for v in ("plain", "plain_repeat", "ours", "ours_snapshot"):
                runs[v] = run_variant(ex, v, script, k, timeout)
            focus = None
            if not ONLY_OURS and runs["ours"].get("trace_bytes") and wanted:
                fr = ex.run(f"{ex.tools_python} {SP}/focus_set.py {runs['ours']['trace_file']} "
                            f"{','.join(wanted)} {ex.trace_dir}/desa_focus_{k}.json", timeout=600)
                focus = tagged(fr["stdout"], "FOCUS:")
            if not ONLY_OURS:
                if focus and focus.get("functions"):
                    runs["pytracer_focus"] = run_variant(ex, "pytracer_focus", script, k, timeout)
                runs["pytracer_full"] = run_variant(ex, "pytracer_full", script, k, timeout)
            base = runs["plain"]
            for v, r in runs.items():
                r["outcome"] = outcome(r)
                r["same_stdout_as_plain"] = r["stdout_clean"] == base["stdout_clean"]
                r["same_outcome_as_plain"] = r["outcome"] == base["outcome"]
                bp, rp = base.get("probe") or {}, r.get("probe") or {}
                r["extra_sql"] = (rp.get("sql_execute", 0) - bp.get("sql_execute", 0)) if bp and rp else None
                r["extra_queryset_evaluations"] = (rp.get("queryset_evaluations", 0) -
                                                   bp.get("queryset_evaluations", 0)) if bp and rp else None
            for v in runs:
                if v in ("ours", "ours_snapshot", "pytracer_focus", "pytracer_full") and runs[v].get("trace_bytes"):
                    runs[v]["stats"] = stats(ex, "ours" if v.startswith("ours") else "pytracer",
                                             runs[v]["trace_file"], wanted)
            so, sp_ = runs["ours"].get("stats") or {}, (runs.get("pytracer_full") or {}).get("stats") or {}
            fo, fp = set(so.get("functions") or []), set(sp_.get("functions") or [])
            overlap = {"ours_only": len(fo - fp), "pytracer_only": len(fp - fo), "both": len(fo & fp),
                       "jaccard": round(len(fo & fp) / len(fo | fp), 3) if fo | fp else None}
            ff = focus_vs_full(ex, runs, k)
            for r in runs.values():
                r.pop("stdout_clean", None)
            result["scripts"].append({"script": script, "runs": runs, "function_overlap": overlap, "focus": focus,
                                      "focus_vs_full": ff})
        result["setup"] = notes
        return result
    finally:
        ex.close()


def row(iid, res):
    out = []
    for s in res.get("scripts", []):
        r = s["runs"]

        def cell(v):
            x = r[v]
            ok = "ok" if x["same_stdout_as_plain"] and x["same_outcome_as_plain"] else "DIFF"
            if x.get("timed_out"):
                ok = "TIMEOUT"
            ts = x.get("tracer_summary") or {}
            if ts.get("status") == "import_error":
                ok = "IMPORT_ERR"
            extra = x.get("extra_queryset_evaluations")
            sq = x.get("extra_sql")
            st = x.get("stats") or {}
            opq = (f"{st['values_opaque']}/{st['values']}" if st.get("values") else "-")
            return (f"{ok:10s} {x['seconds']:7.1f}s {x.get('trace_bytes', 0) / 1e6:8.1f}MB "
                    f"sql+{sq if sq is not None else '?'} qs+{extra if extra is not None else '?'} opaque {opq}")
        out.append(f"{iid[:24]:24s} py{res['python']} {posixpath.basename(s['script']):14s} plain "
                   f"{r['plain']['seconds']:6.1f}s repeat:{'ok' if r['plain_repeat']['same_stdout_as_plain'] else 'DIFF'}"
                   f"\n    ours           {cell('ours')}"
                   f"\n    ours_snapshot  {cell('ours_snapshot')}"
                   + ((f"\n    pytracer_focus {cell('pytracer_focus')}  ({len((s.get('focus') or {}).get('functions') or [])} functions)"
                       if "pytracer_focus" in r else "\n    pytracer_focus (skipped: no hint function was called)")
                      + f"\n    pytracer_full  {cell('pytracer_full')}" if "pytracer_full" in r else "")
                   + (f"\n    functions seen (ours vs py-tracer full): both {s['function_overlap']['both']}, ours only "
                      f"{s['function_overlap']['ours_only']}, py-tracer only {s['function_overlap']['pytracer_only']}"
                      if "pytracer_full" in r else "")
                   + ff_line(s.get("focus_vs_full")))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--max-scripts", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=300, help="per run, seconds")
    ap.add_argument("--out", default="desa_out/tracer_check")
    ap.add_argument("--only-ours", action="store_true", help="skip the py-tracer runs")
    a = ap.parse_args()
    global ONLY_OURS
    ONLY_OURS = a.only_ours
    cfg = load_cfg(None)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for iid in a.ids:
        t0 = time.time()
        try:
            res = check_instance(cfg, iid, a.max_scripts, a.timeout)
        except SystemExit as e:
            res = {"instance_id": iid, "error": str(e)}
        except Exception as e:                         # keep going with the other instances
            res = {"instance_id": iid, "error": f"{type(e).__name__}: {e}"[:2000]}
        res["seconds_total"] = round(time.time() - t0, 1)
        (out / f"{iid}.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
        summary[iid] = res
        print(row(iid, res) if "scripts" in res else f"{iid}: ERROR {res.get('error')}", flush=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
