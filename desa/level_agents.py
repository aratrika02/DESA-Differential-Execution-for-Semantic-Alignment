"""Level investigators (gold-free LLM judges, owner's 3-level design, 2026-12-13). Each answers misaligned yes / no
(yes only with an evidence-backed conflict; no otherwise) with findings and cited evidence.

  implementation  Two steps (owner, 2026-12-13):
                  1. patch analysis: the Stage 2 code analysis agent (all tools) on the base repo WITH THE CANDIDATE
                     PATCH applied plus an unpatched copy. It sees the patch and the buggy source of each changed
                     function, NOT the issue (as Experiment 4's patch-analysis agent), and reports what behaviour the
                     patch changes, with evidence. No verdict.
                  2. judge (Sonnet 5.5, config levels.judge): one LLM call (no tools) with the issue, the Stage 2 issue analysis (audited evidence),
                     the patch, the buggy sources and the patch analysis -> the rules the patch encodes, their
                     relation to the issue, misaligned yes / no.
  scope           One agent (same sandbox setup): is the change too narrow (misses a case the issue requires) or too
                  broad (changes behaviour the issue does not cover)?  Inputs: issue, Stage 2 issue analysis + the
                  suite's focus functions, the fault localization, the candidate patch + its changed functions, the
                  regression checker's results (desa/regression.py; "not run" when it did not trigger).

None of them sees gold, the answer keys or their verdicts, or the deterministic breadth numbers (owner: deterministic
and LLM judgements stay separate). The judge and the scope agent see the definitions of intent / misalignment
(definitions.md without its labelled examples); the patch analysis agent does not (it gives no verdict).

  python -m desa.level_agents --level implementation --instance-id ID [--prompt-only]
  python -m desa.level_agents --level scope --batches 0-10
Writes desa_out/levels/<level>/<id>/<ts>/result.json (+ transcript.json; implementation also analysis.json and
judge_messages.json); latest.txt.
"""
import argparse
import json
import re
import shlex
import time
from pathlib import Path

from code_analysis.agent import CodeAnalysisAgent, _fn
from code_analysis.cli import load_reproduction
from desa.generate import PKG, ROOT, load_cfg, load_evidence, load_instance, render_evidence
from desa.investigator import Investigator, cited_ids, start_benzi_on
from desa.regression import batch_ids, latest, loc_names
from desa.reviewer import definitions_text
from desa.runner import apply_patch, version_patch
from fault_localization.llm import RoleConfig

S = {"type": "string"}
YN = {"type": "string", "enum": ["yes", "no"]}      # owner, 2026-12-13: yes / no only
IDS = {"type": "array", "items": S}

IMPLEMENTATION_REPORT = _fn(
    "implementation_report",
    "Finish: every behavioural rule the patch encodes, each related to the issue, and the overall answer. misaligned = "
    "yes if at least one rule conflicts with the issue's required change or with behaviour that must be preserved, "
    "backed by evidence; otherwise no.",
    {"rules": {"type": "array", "items": {"type": "object", "properties": {
        "rule": {"type": "string", "description": "when <condition>, the code now <behaviour> (before: <old behaviour>)"},
        "where": S,
        "relation": {"type": "string", "enum": ["required_change", "preserves_existing", "conflicts_with_issue",
                                                "conflicts_with_existing", "unrelated", "unclear"]},
        "explanation": S, "evidence_ids": IDS}, "required": ["rule", "where", "relation", "explanation"]}},
     "misaligned": YN, "summary": S}, ["rules", "misaligned", "summary"])

SCOPE_REPORT = _fn(
    "scope_report",
    "Finish: scope findings and the overall answer. misaligned = yes if at least one finding shows the patch too "
    "narrow (fails a case the issue explicitly requests or necessarily implies) or too broad (its rule changes "
    "behaviour existing callers or tests rely on in normal use), backed by evidence; otherwise no.",
    {"findings": {"type": "array", "items": {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["too_narrow", "too_broad", "in_scope", "unclear"]},
        "target": S, "explanation": S, "evidence_ids": IDS}, "required": ["kind", "target", "explanation"]}},
     "misaligned": YN, "summary": S}, ["findings", "misaligned", "summary"])

PATCH_REPORT = _fn(
    "patch_report",
    "Finish: the behaviour changes the patch makes, each with evidence. Describe, do not judge.",
    {"changes": {"type": "array", "items": {"type": "object", "properties": {
        "where": S, "condition": {"type": "string", "description": "which inputs / cases / callers the change applies to"},
        "before": S, "after": S, "who_is_affected": {"type": "string", "description": "callers / paths that reach it"},
        "evidence_ids": IDS}, "required": ["where", "condition", "before", "after"]}},
     "summary": S}, ["changes", "summary"])

LEVELS = {
    "implementation": {"tool": IMPLEMENTATION_REPORT, "prompt": "implementation.md"},       # judge (one call)
    "patch_analysis": {"tool": PATCH_REPORT, "prompt": "patch_analysis.md",
                       "request": "Work out what behaviour the patch changes, for which inputs and callers, with "
                                  "evidence. Then call patch_report."},
    "scope": {"tool": SCOPE_REPORT, "prompt": "scope.md",
              "request": "Judge whether the patch is too narrow or too broad for the issue. Then call scope_report."},
}

SOURCE_SCRIPT = r'''
import ast, json, sys
root, names = sys.argv[1], json.loads(sys.argv[2])
out = {}
for full in names:
    f, qual = full.split("::", 1)
    try:
        src = open(root + "/" + f, encoding="utf-8").read()
        tree = ast.parse(src)
    except Exception as e:
        out[full] = "(cannot read: %s)" % type(e).__name__
        continue
    def find(node, parts):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ch.name == parts[0]:
                return ch if len(parts) == 1 else find(ch, parts[1:])
        return None
    n = find(tree, qual.split("."))
    if n is None:
        out[full] = "(not in the buggy version: added by the patch)"
        continue
    lines = src.splitlines()
    start = min([d.lineno for d in getattr(n, "decorator_list", [])] + [n.lineno])
    end = getattr(n, "end_lineno", None)
    if end is None:                      # Python < 3.8 (older SWE-bench envs): end = before the next line at <= def indent
        ind = len(lines[n.lineno - 1]) - len(lines[n.lineno - 1].lstrip())
        end = len(lines)
        for i in range(n.lineno, len(lines)):
            t = lines[i]
            if t.strip() and not t.lstrip().startswith("#") and len(t) - len(t.lstrip()) <= ind:
                end = i
                break
        while end > n.lineno and not lines[end - 1].strip():
            end -= 1
    out[full] = "\n".join("%5d  %s" % (i + 1, lines[i]) for i in range(start - 1, end))
print("SOURCES:" + json.dumps(out))
'''


def load_level_prompt(name):
    import hashlib
    text = (PKG / "prompts" / name).read_text(encoding="utf-8")
    parts = re.split(r"^=== (SYSTEM|USER) ===$", text, flags=re.M)
    sec = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
    return sec["SYSTEM"], sec["USER"], re.search(r"prompt_version:\s*(\S+)", text).group(1), hashlib.sha256(text.encode()).hexdigest()


def candidate_changed(cfg, iid):
    """The candidate's changed functions (phase-2 focus.json; candidate side only, never gold's)."""
    d = latest(ROOT / cfg["paths"]["phase2_out"] / iid)
    if d is None:
        return None, []
    meta = json.loads((d / "focus.json").read_text(encoding="utf-8"))
    ch = meta["changed"]["candidate"]
    return meta, sorted(set(ch.get("base") or []) | set(ch.get("patched") or []))


def regression_text(cfg, iid):
    d = latest(ROOT / cfg["paths"]["regression_out"] / iid)
    if d is None or not (d / "regression.json").exists():
        return "Not run: the patch changes fewer than the trigger number of functions outside the fault localization."
    r = json.loads((d / "regression.json").read_text(encoding="utf-8"))
    T = r.get("tests") or {}
    s = [f"Functions outside the localization: {', '.join(f.split('::')[-1] for f in (r.get('trigger') or {}).get('outside') or [])}",
         f"Existing repository tests run: {', '.join(T.get('targets') or []) or 'none'}"]
    if T.get("buggy"):
        s.append(f"Buggy: {T['buggy'].get('counts')}; patched: {T['candidate'].get('counts')}")
    c = T.get("pass_to_fail_confirmed") or []
    s.append(f"Pass on buggy -> fail on patched (confirmed): {len(c)}" + (f": {', '.join(c[:15])}" if c else ""))
    for t in c[:5]:
        s.append(f"\n## {t}\n{(T.get('failure_output') or {}).get(t, '')[:1500]}")
    s.append(f"\nChecker agent's answer: regression_found = {r.get('regression_found')}. {r.get('summary') or ''}")
    for f in r.get("findings") or []:
        s.append(f"- [{f.get('kind')}] {f.get('target')}: {f.get('explanation', '')[:800]}")
    if r.get("error"):
        s.append(f"(checker error: {r['error']})")
    return "\n".join(s)


class LevelInvestigator(Investigator):
    def __init__(self, cfg, iid, inst, client, level, make_executor=None):
        super().__init__(cfg, iid, inst, client, make_executor)
        L = cfg["levels"]
        self.level, self.spec = level, LEVELS[level]
        self.rounds = int(L["rounds"])
        self.rc = RoleConfig(**(L["scope_model"] if level == "scope" and L.get("scope_model") else L["model"]))
        self.final_tool = self.spec["tool"]
        self.request_prefix = ""
        self.inputs = {}
        self.sources = {}

    def context(self, sources=None):
        """Placeholders shared by both prompts (no sandbox needed except for `sources`)."""
        cfg, iid = self.cfg, self.iid
        evidence, ev_src, run = load_evidence(cfg, iid)
        meta, changed = candidate_changed(cfg, iid)
        loc = sorted(loc_names(cfg, iid) or [])
        patch = version_patch(cfg, iid, "candidate", self.inst)
        self.inputs = {"evidence": ev_src, "changed": changed, "localized": loc,
                       "suite_focus": (meta or {}).get("suite_focus")}
        src = sources or {}
        return {"{DEFINITIONS}": definitions_text(), "{ISSUE}": self.inst["problem_statement"], "{PATCH}": patch,
                "{EVIDENCE}": render_evidence(evidence, int(cfg["levels"]["evidence_lines"])),
                "{CHANGED}": "\n".join(f"- {f}" for f in changed) or "(none found: module-level change)",
                "{LOCALIZED}": "\n".join(f"- {f}" for f in loc) or "(none)",
                "{FOCUS}": "\n".join(f"- {f}" for f in (meta or {}).get("suite_focus") or []) or "(none)",
                "{SOURCES}": "\n\n".join(f"### {f} (buggy version)\n{t}" for f, t in src.items()) or "(see the patch)",
                "{REGRESSION}": regression_text(cfg, iid)}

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
        _, changed = candidate_changed(self.cfg, self.iid)
        sources = {}
        if changed:
            self.ex.write_file(f"{self.ex.work_dir}/fn_source.py", SOURCE_SCRIPT)
            r = self.ex.run(self.ex.env_prefix + f"python {self.ex.work_dir}/fn_source.py {shlex.quote(self.buggy)} "
                            f"{shlex.quote(json.dumps(changed))}", timeout=300)
            line = next((l for l in (r.get("stdout") or "").splitlines() if l.startswith("SOURCES:")), "SOURCES:{}")
            sources = json.loads(line[len("SOURCES:"):])
        self.sources = sources
        patch = version_patch(self.cfg, self.iid, "candidate", self.inst)
        ap = apply_patch(self.ex, patch)
        if not ap["applied"]:
            raise RuntimeError(f"candidate patch did not apply: {ap.get('error')}")
        build = self.ex.install_tools()
        self.notes["index_build_patched"] = (build["stdout"] + build["stderr"]).strip()[-200:]
        rep, writes = load_reproduction(self.ca_cfg, self.iid)
        if self.level == "patch_analysis":       # patch-only: no reproduction script (it would reveal the issue)
            writes = {}
        scripts = []
        for wpath, content in writes.items():
            path = self.ex.repro_dir + wpath[len("/tmp/repro"):]
            self.ex.write_file(path, content)
            scripts.append(path)
        self.benzi = start_benzi_on(self.ca_cfg, ROOT / self.ca_cfg["paths"]["work"] / self.iid / "candidate", self.ex, self.notes)
        self.agent = CodeAnalysisAgent(executor=self.ex, client=self.client, rc=self.rc, cfg=dict(self.ca_cfg["agent"]),
                                       instance=(dict(self.inst, problem_statement="(not given)") if self.level == "patch_analysis"
                                                 else self.inst),
                                       reproduction=None, scripts=scripts, hints=[], benzi=self.benzi)
        self.messages = self.first_messages(sources, scripts)
        self.tools = [t for t in self.agent.tools(True) if t["function"]["name"] != "finish"] + [self.final_tool]
        self.started = True

    def first_messages(self, sources, scripts, tool_groups=None):
        system, user, self.version, self.sha = load_level_prompt(self.spec["prompt"])
        fname = self.final_tool["function"]["name"]
        groups = tool_groups if tool_groups is not None else self.agent.tool_groups_text().replace("finish", fname)
        rep = self.context(sources)
        rep.update({"{REPO}": self.ex.repo_dir if getattr(self, "ex", None) else "/testbed",
                    "{BUGGY}": getattr(self, "buggy", "/tmp/sdsl_work/buggy_repo"), "{TOOL_GROUPS}": groups,
                    "{ROUNDS}": str(self.rounds), "{SCRIPT}": ", ".join(scripts) or "(none)"})
        for k, v in rep.items():
            user = user.replace(k, v)
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def render_analysis(ans):
    """The patch analysis agent's report + the evidence it cites, as text for the judge."""
    rep = (ans or {}).get("report") or {}
    out = [f"Summary: {rep.get('summary') or '(none)'}"]
    for k, c in enumerate(rep.get("changes") or [], 1):
        out.append(f"\n{k}. {c.get('where')}\n   applies when: {c.get('condition')}\n   before: {c.get('before')}\n"
                   f"   after: {c.get('after')}\n   affects: {c.get('who_is_affected') or '-'}\n"
                   f"   evidence: {', '.join(c.get('evidence_ids') or []) or '-'}")
    ev = (ans or {}).get("evidence") or []
    if ev:
        out.append("\nEVIDENCE ITEMS:")
        for e in ev:
            where = (f"{e.get('file')}:{e.get('start_line')}-{e.get('end_line')}" if e.get("kind") == "code" else
                     f"tool result {e['id']} ({e.get('tool')})" if e.get("kind") == "tool_result" else
                     f"excerpt of {e.get('result_id')} ({e.get('tool')}{', ' + e['exercises'] if e.get('exercises') else ''})")
            out.append(f"[{e['id']}] {where} - {e.get('note', '')}\n{str(e.get('content', ''))[:3000]}")
    return "\n".join(out)


def judge_messages(li, analysis_text, sources_text=None):
    system, user, version, sha = load_level_prompt(LEVELS["implementation"]["prompt"])
    rep = li.context(li.sources)
    rep["{ANALYSIS}"] = analysis_text
    if sources_text is not None:
        rep["{SOURCES}"] = sources_text
    for k, v in rep.items():
        user = user.replace(k, v)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], version, sha


def judge(li, client, analysis_text, sources_text=None):
    """One LLM call, no tools to run: the model answers by calling implementation_report. tool_choice is NOT forced
    (Sonnet with reasoning rejects a forced tool: "tool_choice type tool / any not supported"); if it answers
    without the call, one follow-up asks for it. Two attempts on an LLM error."""
    from fault_localization.llm import LLMError
    msgs, version, sha = judge_messages(li, analysis_text, sources_text)
    rc = RoleConfig(**li.cfg["levels"]["judge"])            # Sonnet 5.5 (owner, 2026-12-13)
    errors, convo = [], list(msgs)
    for attempt in range(3):
        try:
            turn = client.chat_tools(convo, [IMPLEMENTATION_REPORT], rc, role="desa_impl_judge", prompt_hash=sha,
                                     force=bool(errors))
        except LLMError as e:
            errors.append(str(e)[:500])
            continue
        for c in turn.tool_calls or []:
            if c["name"] == "implementation_report":
                try:
                    a = json.loads(c["arguments"] or "{}")
                    if a.get("misaligned") in ("yes", "no"):
                        return a, convo, version, errors
                except json.JSONDecodeError:
                    pass
        errors.append("no valid implementation_report call")
        convo = list(msgs) + [turn.message, {"role": "user", "content": "Answer by calling implementation_report "
                                             "(misaligned must be yes or no)."}]
    return None, convo, version, errors


def results_from_transcript(path, ids):
    """Tool results ('[C12] ...' tool messages) cited by id, recovered from a saved transcript."""
    out = []
    for m in json.loads(Path(path).read_text(encoding="utf-8")):
        if m.get("role") != "tool":
            continue
        t = str(m.get("content") or "")
        mm = re.match(r"\[(C\d+)\]", t)
        if mm and mm.group(1) in ids:
            out.append({"id": mm.group(1), "kind": "tool_result", "tool": "?", "content": t[:6000]})
    return out


def sources_from_transcript(path):
    """The buggy-source block shown to the patch analysis agent (its first message), for --judge-only."""
    msgs = json.loads(Path(path).read_text(encoding="utf-8"))
    m = re.search(r"THOSE FUNCTIONS BEFORE THE CHANGE:\n<<<\n(.*?)\n>>>", msgs[1]["content"], re.S)
    return m.group(1) if m else None


def local_sources(cfg, iid):
    """Buggy source of the candidate's changed functions from the local copy work/<id>/base (if it exists)."""
    import subprocess, sys, tempfile
    base = ROOT / cfg["paths"]["work"] / iid / "base"
    _, changed = candidate_changed(cfg, iid)
    if not base.is_dir() or not changed:
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as fh:
        fh.write(SOURCE_SCRIPT)
    r = subprocess.run([sys.executable, fh.name, str(base), json.dumps(changed)], capture_output=True, text=True, timeout=120)
    line = next((l for l in r.stdout.splitlines() if l.startswith("SOURCES:")), None)
    if not line:
        return None
    src = json.loads(line[len("SOURCES:"):])
    return "\n\n".join(f"### {f} (buggy version)\n{t}" for f, t in src.items())


def judge_only(cfg, iid):
    """Rerun only the judge on the latest implementation run's analysis.json (no sandbox); writes a new run folder."""
    from fault_localization.llm import OpenRouterClient
    base = ROOT / cfg["paths"]["levels_out"] / "implementation" / iid
    prev = latest(base)
    if prev is None or not (prev / "analysis.json").exists():
        print(f"{iid}: no earlier patch analysis")
        return None
    analysis = json.loads((prev / "analysis.json").read_text(encoding="utf-8"))
    if analysis.get("error") or not analysis.get("report"):
        print(f"{iid}: earlier patch analysis failed ({analysis.get('error')})")
        return None
    if (prev / "transcript.json").exists():
        analysis["evidence"] = (analysis.get("evidence") or []) + results_from_transcript(
            prev / "transcript.json", cited_ids(analysis.get("report")) - {e["id"] for e in analysis.get("evidence") or []})
    inst = load_instance(cfg, iid)
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    li = LevelInvestigator(cfg, iid, inst, client, "patch_analysis")
    src = sources_from_transcript(prev / "transcript.json") if (prev / "transcript.json").exists() else None
    if not src or src.startswith("(see the patch)"):          # extraction failed in the sandbox: use the local buggy copy
        src = local_sources(cfg, iid) or src
    t0 = time.time()
    verdict, jmsgs, jversion, jerr = judge(li, client, render_analysis(analysis), src)
    out = base / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    for f in ("analysis.json", "transcript.json"):
        if (prev / f).exists():
            (out / f).write_text((prev / f).read_text(encoding="utf-8"), encoding="utf-8")
    (out / "judge_messages.json").write_text(json.dumps(jmsgs, indent=1, default=str), encoding="utf-8")
    v = verdict or {}
    res = {"instance_id": iid, "level": "implementation", "gold_free": True, "inputs": li.inputs,
           "model": cfg["levels"]["model"]["model"], "judge_model": cfg["levels"]["judge"]["model"],
           "misaligned": v.get("misaligned"), "rules": v.get("rules"), "summary": v.get("summary"),
           "analysis_changes": len((analysis.get("report") or {}).get("changes") or []),
           "analysis_rounds": analysis.get("rounds"), "analysis_ended_by": analysis.get("ended_by"),
           "analysis_from": prev.name, "judge_errors": jerr, "error": None if verdict else "judge: " + "; ".join(jerr),
           "prompt_version": {"patch_analysis": analysis.get("prompt_version"), "judge": jversion},
           "llm_totals": dict(client.totals.__dict__), "seconds": round(time.time() - t0, 1)}
    (out / "result.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    (base / "latest.txt").write_text(out.name, encoding="utf-8")
    print(f"{iid} [implementation, judge only]: misaligned={res['misaligned']}, {len(res['rules'] or [])} rules"
          f"{' ERROR ' + res['error'][:200] if res['error'] else ''}, cost=${res['llm_totals'].get('cost_usd', 0):.3f} -> {out}")
    return res


def run_one(cfg, iid, level, prompt_only=False):
    from fault_localization.llm import OpenRouterClient
    inst = load_instance(cfg, iid)
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    agent_level = "patch_analysis" if level == "implementation" else level
    li = LevelInvestigator(cfg, iid, inst, client, agent_level)
    if prompt_only:
        msgs = li.first_messages({}, [], tool_groups="(tools listed here at run time)")
        print(msgs[0]["content"] + "\n\n" + msgs[1]["content"] + f"\n\n[{len(msgs[1]['content'])} chars]")
        if level == "implementation":
            jm, _, _ = judge_messages(li, "(the patch analysis report and its evidence go here)")
            print("\n================ JUDGE ================\n" + jm[0]["content"] + "\n\n" + jm[1]["content"]
                  + f"\n\n[{len(jm[1]['content'])} chars]")
        return None
    t0 = time.time()
    out = ROOT / cfg["paths"]["levels_out"] / level / iid / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    ans, err = None, None
    try:
        ans = li.ask(li.spec["request"])
        if ans.get("error"):
            err = ans["error"]
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    finally:
        try:
            li.close()
        except Exception:
            pass
    err = err or li.notes.get("start_error")
    rep = (ans or {}).get("report") or {}
    res = {"instance_id": iid, "level": level, "gold_free": True, "inputs": li.inputs, "notes": li.notes,
           "model": cfg["levels"]["model"]["model"]}
    if level == "implementation":
        res["judge_model"] = cfg["levels"]["judge"]["model"]
    if level == "implementation":
        analysis = {"report": rep, "evidence": (ans or {}).get("evidence"), "ended_by": (ans or {}).get("ended_by"),
                    "rounds": (ans or {}).get("rounds"), "error": err, "prompt_version": getattr(li, "version", None)}
        (out / "analysis.json").write_text(json.dumps(analysis, indent=1, default=str), encoding="utf-8")
        verdict, jmsgs, jversion, jerr = (None, None, None, ["patch analysis failed"]) if err or not rep else \
            judge(li, client, render_analysis(ans))
        if jmsgs:
            (out / "judge_messages.json").write_text(json.dumps(jmsgs, indent=1, default=str), encoding="utf-8")
        v = verdict or {}
        res.update(misaligned=v.get("misaligned"), rules=v.get("rules"), summary=v.get("summary"),
                   analysis_changes=len(rep.get("changes") or []), analysis_rounds=analysis["rounds"],
                   analysis_ended_by=analysis["ended_by"], judge_errors=jerr,
                   error=err or (None if verdict else "judge: " + "; ".join(jerr or [])),
                   prompt_version={"patch_analysis": analysis["prompt_version"], "judge": jversion})
    else:
        res["model"] = li.rc.model
        res.update(misaligned=rep.get("misaligned"), findings=rep.get("findings"), summary=rep.get("summary"),
                   evidence=(ans or {}).get("evidence"), ended_by=(ans or {}).get("ended_by"),
                   rounds=(ans or {}).get("rounds"), error=err, prompt_version=getattr(li, "version", None))
    res.update(llm_totals=dict(client.totals.__dict__), seconds=round(time.time() - t0, 1))
    (out / "result.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    if getattr(li, "messages", None):
        (out / "transcript.json").write_text(json.dumps(li.messages, indent=1, default=str), encoding="utf-8")
    (out.parent / "latest.txt").write_text(out.name, encoding="utf-8")
    n = len(res.get("rules") or res.get("findings") or [])
    extra = (f", analysis {res.get('analysis_changes')} changes in {res.get('analysis_rounds')} rounds"
             if level == "implementation" else f", rounds {res.get('rounds')}")
    print(f"{iid} [{level}]: misaligned={res['misaligned']}, {n} {'rules' if level == 'implementation' else 'findings'}"
          f"{extra}{' ERROR ' + str(res['error']) if res['error'] else ''}, "
          f"cost=${res['llm_totals'].get('cost_usd', 0):.3f}, {res['seconds']}s -> {out}")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True, choices=["implementation", "scope"])
    ap.add_argument("--instance-id")
    ap.add_argument("--batches")
    ap.add_argument("--prompt-only", action="store_true", help="print the first message (no sandbox, no LLM)")
    ap.add_argument("--judge-only", action="store_true", help="implementation: rerun only the judge on the latest analysis")
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    ids = [a.instance_id] if a.instance_id else batch_ids(cfg, a.batches or "0-10")
    for iid in ids:
        if a.judge_only:
            if a.level != "implementation":
                raise SystemExit("--judge-only is for --level implementation")
            judge_only(cfg, iid)
        else:
            run_one(cfg, iid, a.level, a.prompt_only)


if __name__ == "__main__":
    main()
