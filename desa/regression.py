"""Regression checker (gold-free): for a candidate patch that changes functions the fault localizer did not point
to, look for downstream effects of those extra changes.

Trigger: at least `regression.min_outside` changed functions outside the localization (localizer bug_locations
from paths.localization vs the candidate's changed functions in phase-2 focus.json; same matching as the
2026-12-13 analysis). Gold is never used: not in the trigger, not in the sandbox, not shown to the agent.

Steps (one Modal sandbox):
  1. Test selection (code), per outside function: first the test modules named after its source module
     (pkg/mod.py -> test_mod.py or test_*_mod.py), then test modules that mention the function by name (word
     match, ranked by matches; a name in more than `max_name_files` files is too common and falls back to its class
     name); at most `max_files_per_name` per function, `max_test_modules` in total; `exclude_tests` left out.
     Each module runs as its own command (one module that cannot run does not stop the others).
  2. Runs (code): those tests on buggy; candidate patch applied WITHOUT its test-file changes; same tests again.
     Tests that pass on buggy and fail / error on the candidate are rerun on both; a pass -> fail that holds on
     both runs is kept, with its failure output.
  3. Agent: the Stage 2 code analysis agent (all tools, regression.model) on the patched repo + an unpatched
     copy. It sees the issue, the candidate patch, the outside functions and the test results; for each outside
     function it checks callers / downstream behaviour, for each pass -> fail it decides intended change vs
     regression; it ends with regression_report: findings + regression_found yes / no / unclear.

  python -m desa.regression --instance-id ID [--tests-only]
  python -m desa.regression --batches 0-10 --list          # which instances trigger, no sandbox
Writes desa_out/regression/<id>/<ts>/regression.json (+ transcript.json); latest.txt.
"""
import argparse
import collections
import json
import re
import shlex
import time
from pathlib import Path

from code_analysis.agent import CodeAnalysisAgent, _fn
from code_analysis.cli import load_reproduction
from desa.generate import PKG, ROOT, load_cfg, load_instance
from desa.investigator import Investigator, start_benzi_on
from desa.loop import is_test_file
from desa.runner import apply_patch, version_patch
from fault_localization.llm import RoleConfig
from reproduction.agent import restore_repo, status_lines

S = {"type": "string"}
FINDING = {"type": "object", "properties": {
    "target": S, "kind": {"type": "string", "enum": ["regression", "intended_change", "no_effect", "unclear"]},
    "explanation": S, "evidence_ids": {"type": "array", "items": S}}, "required": ["target", "kind", "explanation"]}
REGRESSION_REPORT = _fn(
    "regression_report",
    "Finish: one finding per outside function and per pass->fail test, and the overall answer. regression_found = "
    "yes only if at least one finding is a regression backed by evidence.",
    {"findings": {"type": "array", "items": FINDING}, "regression_found": {"type": "string", "enum": ["yes", "no", "unclear"]},
     "summary": S}, ["findings", "regression_found", "summary"])


# ---------- trigger (localization vs candidate changes) ----------

def latest(base: Path):
    f = base / "latest.txt"
    return base / f.read_text(encoding="utf-8").strip() if f.exists() else None


def loc_names(cfg, iid):
    p = ROOT / cfg["paths"]["localization"] / iid / "localization.json"
    if not p.exists():
        return None
    out = set()
    for b in json.loads(p.read_text(encoding="utf-8")).get("bug_locations") or []:
        q = ".".join(x for x in (b.get("class_name"), b.get("method_name")) if x)
        if q:
            out.add(f"{b['file_path']}::{q}")
    return out


def outside_functions(changed, localized):
    """Changed functions (file::Qual) not equal to, inside, or containing a localized one; test files excluded."""
    out = []
    for f in sorted(changed):
        if is_test_file(f.split("::")[0]):
            continue
        if f in localized or any(f.startswith(n + ".") or n.startswith(f + ".") for n in localized):
            continue
        out.append(f)
    return out


def trigger(cfg, iid):
    d = latest(ROOT / cfg["paths"]["phase2_out"] / iid)
    if d is None:
        return {"status": "no phase-2 output"}
    ch = json.loads((d / "focus.json").read_text(encoding="utf-8"))["changed"]["candidate"]
    loc = loc_names(cfg, iid)
    if loc is None:
        return {"status": "no localization"}
    changed = set(ch.get("base") or []) | set(ch.get("patched") or [])
    out = outside_functions(changed, loc)
    return {"status": "ok", "changed": sorted(changed), "localized": sorted(loc), "outside": out,
            "triggered": len(out) >= int(cfg["regression"]["min_outside"])}


# ---------- patch / test helpers (code, no LLM) ----------

def split_patch(patch: str):
    """[(path, section)] per file of a unified diff."""
    secs = re.split(r"(?m)^(?=diff --git )", patch)
    out = []
    for s in secs:
        m = re.match(r"diff --git a/(\S+) b/(\S+)", s)
        if m:
            out.append((m.group(2), s))
    return out


def source_only(patch: str):
    """Candidate patch without its test-file sections (tests must stay as in the repository)."""
    keep, dropped = [], []
    for path, sec in split_patch(patch):
        (dropped if is_test_file(path) else keep).append((path, sec))
    return "".join(s for _, s in keep), [p for p, _ in dropped]


def search_names(outside):
    """(function, name to grep, fallback class name or None)."""
    out = []
    for f in outside:
        qual = f.split("::", 1)[1]
        parts = qual.split(".")
        name = parts[-1]
        cls = parts[-2] if len(parts) > 1 else None
        if name.startswith("__") or len(name) < 4:
            name, cls = (cls, None) if cls else (name, None)
        out.append((f, name, cls))
    return out


SELECT_SCRIPT = r'''
import json, os, re, sys
root, testdir, names = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
counts = {n: {} for n in names}
pats = {n: re.compile(r"\b%s\b" % re.escape(n)) for n in names}
for dp, dn, fn in os.walk(os.path.join(root, testdir)):
    for f in fn:
        if not f.endswith(".py"):
            continue
        p = os.path.join(dp, f)
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for n, pat in pats.items():
            k = len(pat.findall(text))
            if k:
                counts[n][os.path.relpath(p, root)] = k
files = sorted(os.path.relpath(os.path.join(dp, f), root) for dp, dn, fn in os.walk(os.path.join(root, testdir))
               for f in fn if f.endswith(".py"))
print("SELECT:" + json.dumps({"counts": counts, "files": files}))
'''


def mirror_files(func, all_files):
    """Test modules named after the function's source module: pkg/mod.py -> test_mod.py, test_*_mod.py."""
    stem = func.split("::")[0].rsplit("/", 1)[-1][:-3]
    if stem == "__init__":
        stem = func.split("::")[0].rsplit("/", 2)[-2]
    out = []
    for p in all_files:
        b = p.rsplit("/", 1)[-1]
        if b == f"test_{stem}.py" or (b.startswith("test_") and b.endswith(f"_{stem}.py")):
            out.append(p)
    return sorted(out)


def choose_tests(counts, names, rcfg, all_files=()):
    """Round-robin over outside functions (mirror modules first, then name matches); returns (files, notes)."""
    per, notes = [], {}
    excl = tuple(rcfg.get("exclude_tests") or ())
    is_mod = lambda p: (p.rsplit("/", 1)[-1].startswith("test") and p.endswith(".py") and not p.startswith(excl))
    for f, name, cls in names:
        mirror = [p for p in mirror_files(f, all_files) if is_mod(p)]
        hits = {p: k for p, k in (counts.get(name) or {}).items() if is_mod(p)}
        used = name
        if len(hits) > rcfg["max_name_files"] and cls:
            hits, used = {p: k for p, k in (counts.get(cls) or {}).items() if is_mod(p)}, cls
        if len(hits) > rcfg["max_name_files"]:
            note, ranked = f"'{used}' in {len(hits)} test files: too common", []
        else:
            ranked = sorted(hits, key=lambda p: (-hits[p], p))
            note = f"'{used}' in {len(hits)} test files"
        pick = (mirror + [p for p in ranked if p not in mirror])[: rcfg["max_files_per_name"]]
        notes[f] = f"{note}; module-named tests {len(mirror)}; using {len(pick)}"
        per.append(pick)
    chosen = []
    for i in range(max((len(x) for x in per), default=0)):
        for lst in per:
            if i < len(lst) and lst[i] not in chosen and len(chosen) < rcfg["max_test_modules"]:
                chosen.append(lst[i])
    return chosen, notes


def targets(repo_kind, files, testdir):
    if repo_kind == "django":
        out = []
        for f in files:
            rel = f[len(testdir) + 1:] if f.startswith(testdir + "/") else f
            out.append(rel[:-3].replace("/", "."))
        return out
    return files


DJ_STATUS = re.compile(r"^(?:(\w+) \(([\w.]+)\))?.*? \.\.\. (ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)\s*$")
DJ_HEAD = re.compile(r"^(\w+) \(([\w.]+)\)")
DJ_FAIL = re.compile(r"^(FAIL|ERROR): (\w+) \(([\w.]+)\)", re.M)
PY_LINE = re.compile(r"^(PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)\s+(\S+)", re.M)


def _dj_id(name, path):
    return path if path.endswith("." + name) else f"{path}.{name}"


def parse_results(repo_kind, text):
    """{test id: 'pass' | 'fail' | 'skip'}."""
    res = {}
    if repo_kind == "django":
        head = None
        for line in text.splitlines():
            h = DJ_HEAD.match(line)
            if h:
                head = h
            m = DJ_STATUS.match(line)
            if m:
                name, path = (m.group(1), m.group(2)) if m.group(1) else ((head.group(1), head.group(2)) if head else (None, None))
                if name:
                    st = m.group(3)
                    res[_dj_id(name, path)] = "pass" if st in ("ok", "expected failure") else (
                        "skip" if st.startswith("skipped") else "fail")
                head = None
        for kind, name, path in DJ_FAIL.findall(text):
            res[_dj_id(name, path)] = "fail"
    else:
        for st, tid in PY_LINE.findall(text):
            res[tid] = "pass" if st in ("PASSED", "XFAIL") else ("skip" if st == "SKIPPED" else "fail")
    return res


def failure_text(repo_kind, text, tid, limit=3000):
    """The failure block of one test from the run output (best effort)."""
    if repo_kind == "django":
        name = tid.rsplit(".", 1)[-1]
        m = re.search(rf"^(?:FAIL|ERROR): {re.escape(name)} \([\w.]+\).*?(?=^=+$|^-+\nRan |\Z)", text, re.M | re.S)
    else:
        name = tid.split("::")[-1]
        m = re.search(rf"^_+ {re.escape(name)} _+$.*?(?=^_+ \S.* _+$|^=+ |\Z)", text, re.M | re.S)
    return (m.group(0) if m else "")[:limit]


# ---------- the checker ----------

class RegressionChecker(Investigator):
    def __init__(self, cfg, iid, inst, client, trig, make_executor=None, tests_only=False):
        super().__init__(cfg, iid, inst, client, make_executor)
        R = cfg["regression"]
        self.rcfg = R
        self.rounds = int(R["rounds"])
        self.rc = RoleConfig(**R["model"])
        self.trig = trig
        self.tests_only = tests_only
        self.final_tool = REGRESSION_REPORT
        self.tests = {}

    def _run_tests(self, kind, tgts, timeout):
        """Each target as its own command; merged results, joined output, exit codes per target."""
        res, texts, codes = {}, [], {}
        for t in tgts:
            cmd = self.rcfg["test_cmd"][kind].replace("{targets}", shlex.quote(t))
            r = self.ex.run(self.ex.env_prefix + cmd + " 2>&1", timeout=timeout)
            text = (r.get("stdout") or "") + (r.get("stderr") or "")
            res.update(parse_results(kind, text))
            texts.append(f"##### {t}\n{text}")
            codes[t] = r.get("exit_code")
        return res, "\n".join(texts), codes

    def _start(self):
        from code_analysis.executor import ModalExecutor
        ca = self.ca_cfg
        self.ex = (self.make_executor or (lambda: ModalExecutor(self.iid, ca["sandbox"], self.inst["base_commit"])))()
        hist = self.ex.prepare_history()
        if hist.get("problems"):
            raise RuntimeError(f"git history not clean: {hist['problems']}")
        build = self.ex.install_tools()
        self.notes["index_build"] = (build["stdout"] + build["stderr"]).strip()[-200:]
        self.buggy = f"{self.ex.work_dir}/buggy_repo"
        self.ex.run(f"rm -rf {self.buggy} && cp -a {shlex.quote(self.ex.repo_dir)} {self.buggy} && rm -rf {self.buggy}/.git", timeout=900)
        full = version_patch(self.cfg, self.iid, "candidate", self.inst)
        patch, dropped = source_only(full)
        self.tests["patch_test_files_left_out"] = dropped
        kind = self.inst["repo"].split("/")[-1]
        testdir = self.rcfg["test_dirs"][kind]
        T = self.tests
        before = status_lines(self.ex)

        # 1. selection
        names = search_names(self.trig["outside"])
        grep = sorted({n for _, n, _ in names} | {c for _, _, c in names if c})
        self.ex.write_file(f"{self.ex.work_dir}/select_tests.py", SELECT_SCRIPT)
        r = self.ex.run(self.ex.env_prefix + f"python {self.ex.work_dir}/select_tests.py {shlex.quote(self.ex.repo_dir)} "
                        f"{shlex.quote(testdir)} {shlex.quote(json.dumps(grep))}", timeout=600)
        line = next((l for l in (r.get("stdout") or "").splitlines() if l.startswith("SELECT:")), "SELECT:{}")
        sel = json.loads(line[len("SELECT:"):]) or {}
        files, notes = choose_tests(sel.get("counts") or {}, names, self.rcfg, sel.get("files") or [])
        tg = targets(kind, files, testdir)
        T.update(selection_notes=notes, test_files=files, targets=tg)

        # 2. runs: buggy, candidate (source only), then confirm pass -> fail on both
        to = int(self.rcfg["test_timeout"])
        if tg:
            rb, tb, eb = self._run_tests(kind, tg, to)
            ap = apply_patch(self.ex, patch)
            if not ap["applied"]:
                raise RuntimeError(f"candidate patch did not apply: {ap.get('error')}")
            rcnd, tc, ec = self._run_tests(kind, tg, to)
            p2f = sorted(t for t, v in rcnd.items() if v == "fail" and rb.get(t) == "pass")
            confirmed, outputs = [], {}
            if p2f:
                mods = sorted({m for m in tg if any(t.startswith(m) for t in p2f)}) or tg
                rc2, tc2, _ = self._run_tests(kind, mods, to)
                restore_repo(self.ex, before)
                rb2, _, _ = self._run_tests(kind, mods, to)
                confirmed = [t for t in p2f if rc2.get(t) == "fail" and rb2.get(t) == "pass"]
                outputs = {t: failure_text(kind, tc, t) for t in confirmed}
                ap = apply_patch(self.ex, patch)
                if not ap["applied"]:
                    raise RuntimeError("candidate patch did not re-apply")
            T.update(buggy={"counts": dict(collections.Counter(rb.values())), "exit_code": eb},
                     candidate={"counts": dict(collections.Counter(rcnd.values())), "exit_code": ec},
                     pass_to_fail=p2f, pass_to_fail_confirmed=confirmed, failure_output=outputs,
                     fail_to_pass=sorted(t for t, v in rcnd.items() if v == "pass" and rb.get(t) == "fail"),
                     not_parsed=not rb and not rcnd, buggy_output_tail=tb[-3000:], candidate_output_tail=tc[-3000:])
        else:
            ap = apply_patch(self.ex, patch)
            if not ap["applied"]:
                raise RuntimeError(f"candidate patch did not apply: {ap.get('error')}")
            T.update(pass_to_fail=[], pass_to_fail_confirmed=[], note="no test file mentions the outside functions")
        if self.tests_only:
            self.started = True
            return

        # 3. agent on the patched repo
        build = self.ex.install_tools()
        self.notes["index_build_patched"] = (build["stdout"] + build["stderr"]).strip()[-200:]
        rep, writes = load_reproduction(self.ca_cfg, self.iid)
        scripts = []
        for wpath, content in writes.items():
            path = self.ex.repro_dir + wpath[len("/tmp/repro"):]
            self.ex.write_file(path, content)
            scripts.append(path)
        self.benzi = start_benzi_on(self.ca_cfg, ROOT / self.ca_cfg["paths"]["work"] / self.iid / "candidate", self.ex, self.notes)
        self.agent = CodeAnalysisAgent(executor=self.ex, client=self.client, rc=self.rc, cfg=dict(self.ca_cfg["agent"]),
                                       instance=self.inst, reproduction=None, scripts=scripts, hints=[], benzi=self.benzi)
        system, user, self.version, self.sha = load_regression_prompt()
        intro = (user.replace("{REPO}", self.ex.repo_dir).replace("{BUGGY}", self.buggy)
                 .replace("{TOOL_GROUPS}", self.agent.tool_groups_text().replace("finish", "regression_report"))
                 .replace("{ROUNDS}", str(self.rounds)).replace("{ISSUE}", self.inst["problem_statement"])
                 .replace("{PATCH}", patch).replace("{SCRIPT}", ", ".join(scripts) or "(none)")
                 .replace("{OUTSIDE}", render_outside(self.trig, notes))
                 .replace("{TEST_RESULTS}", render_tests(T)))
        self.messages = [{"role": "system", "content": system}, {"role": "user", "content": intro}]
        self.tools = [t for t in self.agent.tools(True) if t["function"]["name"] != "finish"] + [REGRESSION_REPORT]
        self.started = True


def load_regression_prompt():
    import hashlib
    text = (PKG / "prompts" / "regression.md").read_text(encoding="utf-8")
    parts = re.split(r"^=== (SYSTEM|USER) ===$", text, flags=re.M)
    sec = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
    return sec["SYSTEM"], sec["USER"], re.search(r"prompt_version:\s*(\S+)", text).group(1), hashlib.sha256(text.encode()).hexdigest()


def render_outside(trig, notes):
    lines = [f"- {f}  ({notes.get(f, '')})" for f in trig["outside"]]
    return "\n".join(lines) + f"\n(Localized by the fault localizer: {', '.join(trig['localized']) or 'none'})"


def render_tests(T):
    if not T.get("targets"):
        return T.get("note", "No tests run.")
    s = [f"Test targets run: {', '.join(T['targets'])}",
         f"Buggy: {T['buggy']['counts']}; patched: {T['candidate']['counts']}"]
    if T.get("patch_test_files_left_out"):
        s.append(f"Test files changed by the patch were left out (tests as in the repository): {', '.join(T['patch_test_files_left_out'])}")
    if T.get("not_parsed"):
        s.append("The test output could not be parsed (no per-test results); tail of the buggy run:\n" + (T.get("buggy_output_tail") or ""))
    c = T.get("pass_to_fail_confirmed") or []
    s.append(f"Pass on buggy -> fail on patched (confirmed by a second run of both): {len(c)}"
             + (f"; unconfirmed (flaky): {sorted(set(T['pass_to_fail']) - set(c))}" if set(T.get("pass_to_fail") or []) - set(c) else ""))
    for t in c:
        s.append(f"\n## {t}\n{T['failure_output'].get(t) or '(no failure block found)'}")
    if T.get("fail_to_pass"):
        s.append(f"Fail on buggy -> pass on patched: {', '.join(T['fail_to_pass'][:20])}")
    return "\n".join(s)


REQUEST = ("Check the downstream effects of the patch's changes to the functions listed above (outside the fault "
           "localization), and judge each pass -> fail test. Then call regression_report.")


def batch_ids(cfg, spec):
    lo, _, hi = spec.partition("-")
    ids = []
    for b in range(int(lo), int(hi or lo) + 1):
        f = ROOT / cfg["paths"]["batches"] / f"batch_{b:02d}.txt"
        ids += [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return ids


def run_one(cfg, iid, tests_only=False, force=False):
    from fault_localization.llm import OpenRouterClient
    trig = trigger(cfg, iid)
    if force and trig.get("status") == "ok" and not trig["triggered"]:
        # owner, 2026-12-13: run without the trigger. With no function outside the localization, the tests are chosen
        # for every changed function. Written to paths.regression_forced_out, NOT read by rule A2 or the scope agent.
        trig = dict(trig, forced=True, outside_real=trig["outside"], outside=trig["outside"] or trig["changed"],
                    triggered=True)
    if trig.get("status") != "ok" or not trig["triggered"]:
        print(f"{iid}: not triggered ({trig.get('status')}; outside {len(trig.get('outside') or [])})")
        return None
    inst = load_instance(cfg, iid)
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    rc = RegressionChecker(cfg, iid, inst, client, trig, tests_only=tests_only)
    t0 = time.time()
    out = ROOT / cfg["paths"]["regression_forced_out" if trig.get("forced") else "regression_out"] / iid / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    ans, err = None, None
    try:
        if tests_only:
            rc._start()
        else:
            ans = rc.ask(REQUEST)
            if ans.get("error"):
                err = ans["error"]
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    finally:
        try:
            rc.close()
        except Exception:
            pass
    rep = (ans or {}).get("report") or {}
    res = {"instance_id": iid, "gold_free": True, "trigger": trig, "tests": rc.tests, "error": err or rc.notes.get("start_error"),
           "regression_found": rep.get("regression_found"), "findings": rep.get("findings"), "summary": rep.get("summary"),
           "evidence": (ans or {}).get("evidence"), "ended_by": (ans or {}).get("ended_by"), "rounds": (ans or {}).get("rounds"),
           "notes": rc.notes, "prompt_version": getattr(rc, "version", None), "model": cfg["regression"]["model"]["model"],
           "llm_totals": dict(client.totals.__dict__), "seconds": round(time.time() - t0, 1)}
    (out / "regression.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    if getattr(rc, "messages", None):
        (out / "transcript.json").write_text(json.dumps(rc.messages, indent=1, default=str), encoding="utf-8")
    (out.parent / "latest.txt").write_text(out.name, encoding="utf-8")
    T = rc.tests
    print(f"{iid}: outside {len(trig['outside'])}, tests {len(T.get('targets') or [])} modules, pass->fail "
          f"{len(T.get('pass_to_fail_confirmed') or [])} confirmed, regression_found={res['regression_found']}"
          f"{' ERROR ' + str(res['error']) if res['error'] else ''}, cost=${res['llm_totals'].get('cost_usd', 0):.3f}, "
          f"{res['seconds']}s -> {out}")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id")
    ap.add_argument("--batches")
    ap.add_argument("--list", action="store_true", help="only show which instances trigger")
    ap.add_argument("--tests-only", action="store_true", help="selection + test runs, no agent")
    ap.add_argument("--force", action="store_true", help="run even if not triggered (-> paths.regression_forced_out)")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    ids = [a.instance_id] if a.instance_id else batch_ids(cfg, a.batches or "0-10")
    if a.list:
        n = 0
        for iid in ids:
            t = trigger(cfg, iid)
            n += bool(t.get("triggered"))
            print(f"{iid:30s} {'TRIGGER' if t.get('triggered') else '-':8s} outside {len(t.get('outside') or [])} "
                  f"{t.get('status')} {', '.join(f.split('::')[-1] for f in t.get('outside') or [])[:120]}")
        print(f"{n} of {len(ids)} trigger")
        return
    for iid in ids:
        run_one(cfg, iid, a.tests_only, a.force)


if __name__ == "__main__":
    main()
