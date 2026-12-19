"""DESA phase 1: differential test generation + validation loop, on the BUGGY version only (decisions 2026-12-12).

  T0          the checked reproduction script (repro_out/<id>/latest/reproduce.py), kept as is (no key)
  Anchor      (LLM) writes the most direct tests of the issue, each with one answer key (must_change /
              must_not_break / must_add). Up to `anchor_rounds` rounds; after each round it is told what the
              validator dropped and why, and what the suite still needs. Its phase ends when the suite has
              >= min_must_change tests with a valid must_change check and >= min_must_not_break with a valid
              must_not_break check, or after the last round.
  Validator   (code, desa/validity.judge) every test runs `repeat` times on buggy: drops broken / flaky tests
              and checks that do not hold on buggy as stated.
  Path check  (code) a kept test runs once more under our tracer, with line events in the focus functions.
              Path signature = repo functions called + lines run inside focus functions + call sites into
              focus functions. Focus = fault localization functions + functions enclosing Stage 2 evidence
              lines (agent items + auditor additions; repo test files left out) + their direct callers in T0's trace (fixed before the loop).
              Anchor tests are always kept; an adversary test is kept only if its signature adds something no
              suite test has (`new_path_parts`: focus lines + call sites into focus functions) and reaches a
              minimum (`min_new`: >= 1 new call site OR >= 3 new focus lines), else it is a surface variant
              (decided 2026-12-12 after batch 1: new setup functions alone, or 1 incidental line, are not a new path).
  Adversary   (LLM) sees the issue, the evidence and every suite test with its path, as "not these"; writes
              ONE test reaching the issue's behaviour through a different path; it re-enters at the validator.
              Up to `adversary_tries` tries; ends early after `surface_streak` surface variants in a row
              (a kept test resets the count; a test dropped by the validator neither counts nor resets).
  Stop rule   the anchor minimum + >= min_adversary kept adversary tests (2). Not met -> "below minimum".

No agent sees a patch or the SWE-bench tests. One fresh sandbox per round / try (no state carried over).

  python -m desa.loop --instance-id ID
Writes desa_out/loop/<id>/<timestamp>/: suite.json (kept inputs, runner-compatible), paths.json, log.json,
tests/<id>.py (every generated script), repro/reproduce.py; latest.txt.
  python -m desa.runner --instance-id ID --suite desa_out/loop/ID/<ts>/suite.json --versions gold candidate --trace
"""
import argparse
import glob
import hashlib
import json
import re
import shlex
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

import yaml

from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig
from fault_localization.parsing import extract_json
from desa.generate import PKG, ROOT, SAFE_ID, load_cfg, load_evidence, load_instance, render_evidence
from desa.keys import validate_key
from desa.runner import OBS_HELPER, TOOLS_DIR, TRACE_DIR, TRACER, INPUTS_DIR, run_input, sandbox_path, tagged
from desa.validity import judge

FOCUS_TOOL = PKG / "sandbox_tools" / "focus_functions.py"
PATH_TOOL = PKG / "sandbox_tools" / "path_sig.py"
ANCHOR_CATS = {"bug_revealing", "contract", "preservation"}
ADVERSARY_CATS = ANCHOR_CATS | {"other_implementation"}
PARTS = ("functions", "focus_lines", "focus_callers")


# ---------------------------------------------------------------- prompts
def load_prompt(name: str) -> dict:
    text = (PKG / "prompts" / name).read_text(encoding="utf-8")
    parts = re.split(r"^=== (SYSTEM|USER|FEEDBACK) ===$", text, flags=re.M)
    sec = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
    sec["version"] = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    sec["sha"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return sec


def fill(t: str, **kw) -> str:
    for k, v in kw.items():
        t = t.replace("{" + k + "}", str(v))
    return t


def clip(s, n):
    s = s if isinstance(s, str) else json.dumps(s, default=str)
    return s if len(s) <= n else s[:n] + f"...[{len(s) - n} more chars]"


# ---------------------------------------------------------------- sandbox
class Box:
    """One fresh sandbox on the buggy version: tools copied in, repo restored after every run."""

    def __init__(self, cfg, make_executor: Callable):
        self.cfg, self.make_executor, self.ex = cfg, make_executor, None

    def __enter__(self):
        from reproduction.agent import status_lines
        self.ex = self.make_executor()
        hist = self.ex.prepare_history()
        if hist.get("problems"):
            self.ex.close()
            raise RuntimeError(f"git history not clean: {hist['problems']}")
        for src in (TRACER, OBS_HELPER, FOCUS_TOOL, PATH_TOOL):
            self.ex.write_file(f"{TOOLS_DIR}/{src.name}", src.read_text(encoding="utf-8"))
        self.ex.run(f"mkdir -p {INPUTS_DIR}/tests {TRACE_DIR} /tmp/repro")
        self.before = status_lines(self.ex)
        return self

    def __exit__(self, *exc):
        self.ex.close()

    def restore(self):
        from reproduction.agent import restore_repo
        return restore_repo(self.ex, self.before)

    def put(self, x: dict, src: str):
        self.ex.write_file(sandbox_path(x), src)

    def validate(self, x: dict) -> dict:
        r = self.cfg["runner"]
        runs, dirty = [], []
        for _ in range(int(self.cfg["loop"]["repeat"])):
            res = run_input(self.ex, x, r["timeout"], False, r["max_trace_events"])
            res["timed_out"] = res["timed_out"] or res["exit_code"] is None
            runs.append(res)
            dirty += self.restore()
        v = judge(x, {"runs": runs})
        if dirty:
            v["repo_changed"] = sorted(set(dirty))
        return v

    def focus_functions(self, named: List[dict], ranges: List[dict]) -> dict:
        self.ex.write_file(f"{TOOLS_DIR}/focus_in.json", json.dumps({"named": named, "ranges": ranges}))
        r = self.ex.run(self.ex.env_prefix + f"python {TOOLS_DIR}/focus_functions.py {shlex.quote(self.ex.repo_dir)} "
                        f"{TOOLS_DIR}/focus_in.json", timeout=300)
        return tagged(r["stdout"], "FOCUS:") or {"focus": [], "missing": [], "error": (r["stdout"] + r["stderr"])[-1500:]}

    def path(self, x: dict, focus: List[str]) -> dict:
        """One traced run (line events in the focus functions) -> path signature."""
        r = self.cfg["runner"]
        script = sandbox_path(x)
        trace = f"{TRACE_DIR}/{x['id']}.jsonl"
        self.ex.write_file(f"{TOOLS_DIR}/focus.json", json.dumps(focus))
        names = ",".join(sorted({k.split("::", 1)[1] for k in focus}))
        state = f" --state-functions {shlex.quote(names)}" if names else ""
        env = f"PYTHONHASHSEED=0 PYTHONPATH={self.ex.repo_dir}:{TOOLS_DIR}"
        t = r["timeout"]
        cmd = (f"cd {shlex.quote(str(Path(script).parent))} && {env} timeout {t} python {TOOLS_DIR}/tracer.py "
               f"--mode function --root {self.ex.repo_dir} --out {trace} --max-events {r['max_trace_events']} "
               f"--timeout {t}{state} --script {script}")
        t0 = time.time()
        run = self.ex.run(self.ex.env_prefix + cmd, timeout=t + 60)
        self.restore()
        summary = tagged(run["stdout"], "TRACE_SUMMARY:")
        s = self.ex.run(f"python {TOOLS_DIR}/path_sig.py {trace} {TOOLS_DIR}/focus.json; rm -f {trace}", timeout=300)
        sig = tagged(s["stdout"], "PATH:")
        out = {"seconds": round(time.time() - t0, 1), "exit_code": run["exit_code"], "tracer_summary": summary}
        if not sig or not sig.get("functions"):
            out["error"] = "no trace events" + (f": {clip(run['stderr'][-800:], 800)}" if run.get("stderr") else "")
            return out
        out["sig"] = sig
        return out


# ---------------------------------------------------------------- suite bookkeeping
def elements(sig: Optional[dict], parts) -> set:
    return {f"{p}|{x}" for p in parts for x in (sig or {}).get(p, [])}


def counts(suite: List[dict]) -> dict:
    def has(t, kind):
        return any(e["kind"] == kind for e in t.get("expectations") or [])
    return {"must_change": sum(has(t, "must_change") for t in suite),
            "must_not_break": sum(has(t, "must_not_break") for t in suite),
            "adversary": sum(t["role"] == "adversary" for t in suite)}


def new_counts(new: List[str]) -> Dict[str, int]:
    by: Dict[str, int] = {}
    for x in new:
        part = x.split("|", 1)[0]
        by[part] = by.get(part, 0) + 1
    return by


def enough_new(by: Dict[str, int], min_new: Dict[str, int]) -> bool:
    """New path if ANY part reaches its minimum (min_new empty: any new element counts)."""
    if not min_new:
        return sum(by.values()) > 0
    return any(by.get(p, 0) >= n for p, n in min_new.items())


MIN_WORDS = {"focus_callers": "new call site(s) into a focus function", "focus_lines": "new line(s) in the focus functions",
             "functions": "new repo function(s) called"}


def min_text(min_new: Dict[str, int]) -> str:
    return " or ".join(f"at least {n} {MIN_WORDS[p]}" for p, n in min_new.items()) or "at least 1 new path element"


def anchor_met(c, L):
    return c["must_change"] >= L["min_must_change"] and c["must_not_break"] >= L["min_must_not_break"]


def stop_met(c, L):
    return anchor_met(c, L) and c["adversary"] >= L["min_adversary"]


def needed_text(c, L):
    need = []
    if c["must_change"] < L["min_must_change"]:
        need.append(f"{L['min_must_change'] - c['must_change']} more test(s) with a valid must_change check")
    if c["must_not_break"] < L["min_must_not_break"]:
        need.append(f"{L['min_must_not_break'] - c['must_not_break']} more test(s) with a valid must_not_break check")
    return "; ".join(need) or "nothing (minimum reached)"


def accept(t, ev_ids, taken, cats) -> List[str]:
    if not isinstance(t, dict):
        return ["not an object"]
    p = validate_key(t)
    tid = str(t.get("id", ""))
    if not SAFE_ID.match(tid) or tid in taken:
        p.append(f"bad or repeated id {tid!r}")
    if t.get("category") not in cats:
        p.append(f"category {t.get('category')!r} not allowed here (use one of {sorted(cats)})")
    if not str(t.get("script", "")).strip():
        p.append("no script")
    elif "desa_obs" not in str(t.get("script", "")):
        p.append("script does not use desa_obs")
    return p


LINE_PREFIX = re.compile(r"^(\S+\.py):(\d+)\|")


def blocks(file: str, nums) -> List[dict]:
    """Contiguous runs of line numbers -> ranges."""
    nums, out = sorted(set(int(n) for n in nums)), []
    for n in nums:
        if out and n == out[-1]["end"] + 1:
            out[-1]["end"] = n
        else:
            out.append({"file": file, "start": n, "end": n})
    return out


def evidence_ranges(evidence: List[dict]) -> List[dict]:
    """File line ranges of the evidence, for the focus set.
    Agent items: file + start_line / end_line. Auditor additions (added_by, no start_line): the file:line|
    prefixes of their content lines (a candidate can span several files), else file + line_numbers."""
    out = []
    for e in evidence:
        if e.get("file") and e.get("start_line") is not None:
            out.append({"file": e["file"], "start": e["start_line"], "end": e.get("end_line")})
        elif e.get("added_by"):
            per: Dict[str, list] = {}
            for line in str(e.get("content", "")).splitlines():
                m = LINE_PREFIX.match(line)
                if m:
                    per.setdefault(m.group(1), []).append(m.group(2))
            if not per and e.get("file") and e.get("line_numbers"):
                per[e["file"]] = e["line_numbers"]
            for f, nums in per.items():
                out += blocks(f, nums)
    return out


def is_test_file(path: str) -> bool:
    """Repository test files (never run by the suite scripts): left out of the focus set."""
    parts = path.split("/")
    base = parts[-1]
    return (any(x in ("tests", "test", "testing") for x in parts[:-1]) or base.startswith("test_")
            or base.endswith("_test.py") or base == "conftest.py")


def compress(nums: List[int]) -> str:
    nums, out, i = sorted(set(nums)), [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ",".join(out)


def path_text(sig: Optional[dict], focus: List[str]) -> str:
    if not sig:
        return "path: not recorded"
    called = set(sig.get("functions") or [])
    by_fn: Dict[str, List[int]] = {}
    for l in sig.get("focus_lines") or []:
        fn, _, n = l.rpartition(":")
        by_fn.setdefault(fn, []).append(int(n))
    reached = [f for f in focus if f in called]
    lines = [f"  {f} (lines {compress(by_fn.get(f, []))})" for f in reached]
    edges = [f"  {e}" for e in sig.get("focus_callers") or []]
    return (f"path: {len(called)} repo functions called; focus functions reached: {len(reached)}\n"
            + ("\n".join(lines) or "  (none)") + "\n call sites into focus functions:\n" + ("\n".join(edges) or "  (none)"))


def closest(sig, suite, parts) -> Optional[str]:
    mine = elements(sig, parts)
    best, score = None, -1.0
    for t in suite:
        other = elements(t.get("path_sig"), parts)
        if not other:
            continue
        s = len(mine & other) / max(1, len(mine | other))
        if s > score:
            best, score = t["id"], s
    return best


def key_text(t) -> str:
    out = []
    for e in t.get("expectations") or []:
        out.append(f"  {e['id']} {e['kind']} on {e['obs']}: on_fix {json.dumps(e.get('on_fix'))}"
                   + (f", on_buggy {json.dumps(e.get('on_buggy'))}" if e.get("on_buggy") else ""))
    return "\n".join(out) or "  (no answer key: compared as is)"


def suite_text(suite, scripts, focus, n) -> str:
    parts = []
    for t in suite:
        parts.append(f"### {t['id']} [{t['role']}] {t.get('title', '')} ({t.get('category')})\nanswer key:\n{key_text(t)}\n"
                     f"{path_text(t.get('path_sig'), focus)}\nscript:\n{clip(scripts[t['id']], n)}")
    return "\n\n".join(parts)


def verdict_text(tid, v, path=None) -> str:
    if not v.get("kept"):
        s = f"{tid}: DROPPED ({v.get('reason')})"
        if v.get("stderr_tail"):
            s += f"\n  stderr tail: {clip(v['stderr_tail'][-800:], 800)}"
        for e in v.get("expectations") or []:
            s += f"\n  {e['id']} {e['kind']}: {e['reason']}; observed {clip(e.get('observed'), 300)}"
        return s
    s = f"{tid}: KEPT"
    for e in v.get("expectations") or []:
        s += f"\n  {e['id']} {e['kind']}: " + ("valid" if e["valid"] else
                                                f"DROPPED ({e['reason']}); observed {clip(e.get('observed'), 300)}")
    if path and path.get("error"):
        s += f"\n  (path not recorded: {path['error']})"
    return s


# ---------------------------------------------------------------- the loop
class Loop:
    def __init__(self, cfg, iid, issue, evidence, named, repro_src, client, make_executor, out: Path):
        self.cfg, self.L, self.iid = cfg, cfg["loop"], iid
        self.issue, self.evidence, self.named, self.repro_src = issue, evidence, named, repro_src
        self.client, self.make_executor, self.out = client, make_executor, out
        self.parts = [p for p in self.L["new_path_parts"] if p in PARTS]
        self.min_new = {k: int(v) for k, v in (self.L.get("min_new") or {}).items() if k in self.parts}
        self.min_text = min_text(self.min_new)
        self.ev_ids = {e["id"] for e in evidence}
        self.ev_text = render_evidence(evidence, self.L["evidence_lines"])
        self.suite: List[dict] = []
        self.scripts: Dict[str, str] = {}
        self.taken: set = set()
        self.log: List[dict] = []
        self.focus: List[str] = []
        (out / "tests").mkdir(parents=True, exist_ok=True)

    def box(self):
        return Box(self.cfg, self.make_executor)

    def say(self, msg):
        print(f"{self.iid}: {msg}", flush=True)

    def llm(self, role, conv, prompt) -> (Optional[dict], str, List[str]):
        rc = RoleConfig(**{k: v for k, v in self.L[role].items()})
        errors, text = [], ""
        for i in range(int(self.L["attempts"])):
            try:
                resp = self.client.chat(conv, rc, role=f"desa_{role}", prompt_hash=prompt["sha"], json_mode=True,
                                        force=i > 0)
                text = resp.text
                return extract_json(text), text, errors
            except (LLMError, ValueError) as e:
                errors.append(str(e)[:2000])
        return None, text, errors

    # -- setup: T0 + focus set
    def setup(self):
        ranges = [r for r in evidence_ranges(self.evidence) if not is_test_file(r["file"])]
        named = [n for n in self.named if n.get("file") and not is_test_file(n["file"])]
        t0 = None
        if self.repro_src:
            t0 = {"id": "T0", "title": "checked reproduction script", "category": "reproduction",
                  "role": "reproduction", "round": 0, "file": "repro/reproduce.py", "expectations": []}
            (self.out / "repro").mkdir(exist_ok=True)
            (self.out / "repro" / "reproduce.py").write_text(self.repro_src, encoding="utf-8")
        with self.box() as b:
            f = b.focus_functions(named, ranges)
            base = f.get("focus") or []
            entry = {"step": "setup", "focus_base": base, "focus_missing": f.get("missing"), "focus_error": f.get("error")}
            focus = list(base)
            if t0:
                b.put(t0, self.repro_src)
                v = b.validate(t0)
                entry["t0_verdict"] = v
                if v["kept"]:
                    p = b.path(t0, base)
                    callers = [c for c in ((p.get("sig") or {}).get("callers_of_focus") or []) if c not in focus]
                    focus += callers
                    entry["focus_callers_added"] = callers
            focus = focus[: int(self.L["max_focus"])]
            self.focus = focus
            entry["focus"] = focus
            if t0 and entry["t0_verdict"]["kept"]:
                p = b.path(t0, focus)
                t0["path_sig"], t0["path_info"] = p.get("sig"), {k: v for k, v in p.items() if k != "sig"}
                self.suite.append(t0)
                self.scripts["T0"] = self.repro_src
                self.taken.add("T0")
        self.log.append(entry)
        self.say(f"focus {len(self.focus)} functions ({len(base)} from localization + evidence); T0 "
                 + ("none" if not t0 else ("kept" if entry["t0_verdict"]["kept"] else f"DROPPED ({entry['t0_verdict']['reason']})")))

    def check_tests(self, tests: List[dict], role: str, rnd: int) -> List[dict]:
        """Validator + path check for accepted tests, in one fresh sandbox. Returns per-test results."""
        results = []
        with self.box() as b:
            for t in tests:
                x = {k: t.get(k) for k in ("id", "title", "category", "evidence", "level", "basis", "allowed_variation",
                                           "unspecified", "expectations", "path_idea") if k in t}
                x.update({"file": f"tests/{t['id']}.py", "role": role, "round": rnd})
                b.put(x, t["script"])
                v = b.validate(x)
                res = {"id": t["id"], "verdict": v, "test": x}
                if v["kept"]:
                    valid = {e["id"] for e in v.get("expectations") or [] if e["valid"]}
                    x["expectations"] = [e for e in x["expectations"] if e["id"] in valid]
                    res["path"] = b.path(x, self.focus)
                results.append(res)
        return results

    def add(self, res):
        x = res["test"]
        p = res.get("path") or {}
        x["path_sig"], x["path_info"] = p.get("sig"), {k: v for k, v in p.items() if k != "sig"}
        self.suite.append(x)

    def generated(self, t):
        tid = t["id"]
        self.taken.add(tid)
        self.scripts[tid] = t["script"]
        (self.out / "tests" / f"{tid}.py").write_text(t["script"], encoding="utf-8")

    # -- anchor phase
    def anchor(self):
        P = load_prompt("anchor.md")
        g = self.cfg["generator"]
        user = fill(P["USER"], N_MIN=g["n_min"], N_MAX=g["n_max"], MIN_CHANGE=self.L["min_must_change"],
                    MIN_KEEP=self.L["min_must_not_break"], ISSUE=self.issue, EVIDENCE=self.ev_text,
                    REPRO=self.repro_src or "(none available)")
        conv = [{"role": "system", "content": P["SYSTEM"]}, {"role": "user", "content": user}]
        for rnd in range(1, int(self.L["anchor_rounds"]) + 1):
            raw, text, errors = self.llm("anchor", conv, P)
            conv.append({"role": "assistant", "content": text or "(no answer)"})
            lines, accepted, rejected = [], [], []
            for t in (raw or {}).get("tests") or []:
                probs = accept(t, self.ev_ids, self.taken | {a["id"] for a in accepted}, ANCHOR_CATS)
                if probs:
                    rejected.append({"id": t.get("id") if isinstance(t, dict) else None, "problems": probs})
                    lines.append(f"{t.get('id') if isinstance(t, dict) else '?'}: REJECTED before running ({'; '.join(probs)})")
                else:
                    accepted.append(t)
            for t in accepted:
                self.generated(t)
            results = self.check_tests(accepted, "anchor", rnd) if accepted else []
            for r in results:
                if r["verdict"]["kept"]:
                    self.add(r)
                lines.append(verdict_text(r["id"], r["verdict"], r.get("path")))
            if raw is None:
                lines.insert(0, "Your answer could not be read as the JSON shape asked for." +
                             (f" Error: {clip(errors[-1], 500)}" if errors else ""))
            c = counts(self.suite)
            self.log.append({"step": "anchor", "round": rnd, "errors": errors, "raw_text": text, "rejected": rejected,
                             "results": [{"id": r["id"], "kept": r["verdict"]["kept"], "verdict": r["verdict"],
                                          "path_info": {k: v for k, v in (r.get("path") or {}).items() if k != "sig"}}
                                         for r in results], "counts": c})
            self.say(f"anchor round {rnd}: {len(accepted)} tests run, {sum(r['verdict']['kept'] for r in results)} kept, "
                     f"{len(rejected)} rejected; suite must_change {c['must_change']}, must_not_break {c['must_not_break']}")
            if anchor_met(c, self.L):
                break
            if rnd < int(self.L["anchor_rounds"]):
                conv.append({"role": "user", "content": fill(
                    P["FEEDBACK"], ROUND=rnd, RESULTS="\n".join(lines) or "(no tests)", N_CHANGE=c["must_change"],
                    N_KEEP=c["must_not_break"], NEEDED=needed_text(c, self.L), N_MORE=self.L["anchor_more"])})
        return P["version"]

    # -- adversary phase
    def adversary(self):
        P = load_prompt("adversary.md")
        user = fill(P["USER"], MIN_NEW=self.min_text, FOCUS=", ".join(self.focus) or "(none found)", ISSUE=self.issue, EVIDENCE=self.ev_text,
                    SUITE=suite_text(self.suite, self.scripts, self.focus, self.L["suite_script_chars"]))
        conv = [{"role": "system", "content": P["SYSTEM"]}, {"role": "user", "content": user}]
        streak = 0
        for k in range(1, int(self.L["adversary_tries"]) + 1):
            if stop_met(counts(self.suite), self.L):
                break
            raw, text, errors = self.llm("adversary", conv, P)
            conv.append({"role": "assistant", "content": text or "(no answer)"})
            t = (raw or {}).get("test")
            if t is None and isinstance((raw or {}).get("tests"), list) and raw["tests"]:
                t = raw["tests"][0]
            entry = {"step": "adversary", "try": k, "errors": errors, "raw_text": text}
            outcome, result = None, ""
            probs = accept(t, self.ev_ids, self.taken, ADVERSARY_CATS) if raw is not None else ["answer not readable as JSON"]
            if probs:
                outcome = "rejected"
                result = f"Your test was rejected before running: {'; '.join(probs)}."
                entry["problems"] = probs
            else:
                self.generated(t)
                r = self.check_tests([t], "adversary", k)[0]
                v, p = r["verdict"], r.get("path") or {}
                entry.update(id=t["id"], verdict=v, path_info={kk: vv for kk, vv in p.items() if kk != "sig"})
                if not v["kept"]:
                    outcome = "dropped"
                    result = "Your test was dropped by the validator.\n" + verdict_text(t["id"], v)
                elif not p.get("sig"):
                    outcome = "dropped"
                    result = f"Your test {t['id']} passed the validator but its path could not be recorded ({p.get('error')})."
                else:
                    have = set().union(*[elements(s.get("path_sig"), self.parts) for s in self.suite]) if self.suite else set()
                    new = sorted(elements(p["sig"], self.parts) - have)
                    entry["new_elements"] = new[:200]
                    entry["n_new"] = len(new)
                    by = new_counts(new)
                    entry["new_by_part"] = by
                    if enough_new(by, self.min_new):
                        outcome = "kept"
                        self.add(r)
                        streak = 0
                        result = (f"Your test {t['id']} was kept: its path adds {len(new)} new element(s), e.g. "
                                  + "; ".join(new[:5]) + f"\n{verdict_text(t['id'], v)}\n{path_text(p['sig'], self.focus)}")
                    else:
                        outcome = "surface_variant"
                        streak += 1
                        dup = closest(p["sig"], self.suite, self.parts)
                        entry["same_path_as"] = dup
                        entry["below_minimum"] = bool(new)
                        what = (f"it adds only {by.get('focus_lines', 0)} new line(s) in the focus functions and "
                                f"{by.get('focus_callers', 0)} new call site(s) into them" if new else
                                "it adds no new lines in the focus functions and no new call sites into them")
                        result = (f"Your test {t['id']} is a surface variant: {what}; its path is closest to {dup}. "
                                  f"A different path needs {self.min_text}.\n{path_text(p['sig'], self.focus)}")
            entry["outcome"] = outcome
            entry["surface_streak"] = streak
            entry["counts"] = counts(self.suite)
            self.log.append(entry)
            self.say(f"adversary try {k}: {outcome}" + (f" ({entry.get('n_new')} new path elements)" if outcome == "kept" else "")
                     + (f" (same path as {entry.get('same_path_as')}, streak {streak})" if outcome == "surface_variant" else ""))
            if streak >= int(self.L["surface_streak"]):
                break
            conv.append({"role": "user", "content": fill(P["FEEDBACK"], RESULT=result)})
        return P["version"]

    def run(self) -> dict:
        t0 = time.time()
        self.setup()
        av = self.anchor()
        dv = self.adversary()
        c = counts(self.suite)
        status = "met" if stop_met(c, self.L) else "below minimum"
        totals = getattr(self.client, "totals", None)
        light = [{k: v for k, v in t.items() if k != "path_sig"} for t in self.suite]
        for t, s in zip(light, self.suite):
            t["path_counts"] = {p: len((s.get("path_sig") or {}).get(p, [])) for p in PARTS}
        suite = {"instance_id": self.iid, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "status": status, "counts": c,
                 "focus": self.focus, "prompts": {"anchor": av, "adversary": dv},
                 "models": {r: self.L[r]["model"] for r in ("anchor", "adversary")},
                 "loop_settings": {k: v for k, v in self.L.items() if k not in ("anchor", "adversary")},
                 "seconds": round(time.time() - t0, 1),
                 "llm_totals": dict(totals.__dict__) if totals is not None else None, "inputs": light}
        (self.out / "suite.json").write_text(json.dumps(suite, indent=2), encoding="utf-8")
        (self.out / "paths.json").write_text(json.dumps({t["id"]: t.get("path_sig") for t in self.suite}), encoding="utf-8")
        (self.out / "log.json").write_text(json.dumps(self.log, indent=1, default=str), encoding="utf-8")
        return suite


# ---------------------------------------------------------------- inputs from files
def load_named(cfg, iid) -> (List[dict], Optional[str]):
    base = ROOT / cfg["paths"]["localization"] / iid
    hits = sorted(glob.glob(str(base / "**" / "localization.json"), recursive=True), key=lambda p: Path(p).stat().st_mtime)
    if not hits:
        return [], None
    d = json.loads(Path(hits[-1]).read_text(encoding="utf-8"))
    named = [{"file": b.get("file_path"), "class": b.get("class_name") or None, "method": b.get("method_name")}
             for b in d.get("bug_locations") or []]
    return named, str(Path(hits[-1]).relative_to(ROOT))


def load_repro(cfg, iid) -> (Optional[str], dict):
    base = ROOT / cfg["paths"]["repro_out"] / iid
    latest = base / "latest.txt"
    if not latest.exists():
        return None, {"source": None}
    run = base / latest.read_text(encoding="utf-8").strip()
    info = {"source": str(run.relative_to(ROOT))}
    rj = run / "reproduction.json"
    if rj.exists():
        info["status"] = json.loads(rj.read_text(encoding="utf-8")).get("status")
    s = run / "reproduce.py"
    return (s.read_text(encoding="utf-8") if s.exists() else None), info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--run", help="Stage 2 run folder (default: latest)")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    iid = a.instance_id
    inst = load_instance(cfg, iid)
    evidence, ev_src, run = load_evidence(cfg, iid, a.run)
    named, loc_src = load_named(cfg, iid)
    repro_src, repro_info = load_repro(cfg, iid)
    out = ROOT / cfg["paths"]["loop_out"] / iid / time.strftime("%Y%m%d-%H%M%S")
    from code_analysis.executor import ModalExecutor
    sb = yaml.safe_load((ROOT / cfg["sandbox_from"]).read_text(encoding="utf-8"))["sandbox"]
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    loop = Loop(cfg, iid, inst["problem_statement"], evidence, named, repro_src, client,
                lambda: ModalExecutor(iid, sb, inst["base_commit"]), out)
    suite = loop.run()
    meta = json.loads((out / "suite.json").read_text(encoding="utf-8"))
    meta.update(evidence_source=ev_src, stage2_run=run, localization_source=loc_src, reproduction=repro_info)
    (out / "suite.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (out.parent / "latest.txt").write_text(out.name, encoding="utf-8")
    c, t = suite["counts"], suite["llm_totals"] or {}
    roles = {}
    for x in suite["inputs"]:
        roles[x["role"]] = roles.get(x["role"], 0) + 1
    print(f"{iid}: {suite['status']}: kept {roles}, must_change {c['must_change']}, must_not_break {c['must_not_break']}, "
          f"adversary {c['adversary']}, cost=${t.get('cost_usd', 0):.4f}, {suite['seconds']}s -> {out}")


if __name__ == "__main__":
    main()
