"""Stage 2 code analysis agent: one LLM tool-calling loop over three tool groups.

  structural retrieval  AutoCodeRover APIs + get_source / get_symbol / get_file_tree / get_file_skeleton /
                        get_enclosing_scope (sandbox_tools/acr_tool.py, run in the sandbox)
  call graph, data flow Benzi MCP tools on the allowlist (benzi.py; optional)
  runtime evidence      run_python, trace_execution (sandbox_tools/tracer.py under the instance's own
                        Python), write_script, list_scripts
The LLM decides what to call. Stage 1 locations are given as hints. Every tool result gets an id [C<n>];
evidence is recorded with add_evidence (exact file lines, copied by the tool) or add_tool_evidence (an
exact excerpt of an earlier result, checked line by line). A repeated identical call is answered with
a pointer to the first result. The agent's own report (finish) is kept apart from the evidence.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shlex
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig

PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "agent.md"
ROLES = ("diagnostic", "specification")
EXERCISES = ("real_code", "simulated_logic")      # what a runtime evidence item exercised
RUNTIME_TOOLS = ("run_python", "trace_execution")


def _fn(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required}}}


S, I = {"type": "string"}, {"type": "integer"}
STRUCTURAL = [
    _fn("search_class", "Class signature (header and method def lines) of every class with this name.", {"cls": S}, ["cls"]),
    _fn("search_class_in_file", "Class signature of the class with this name in the given file.", {"cls": S, "file": S}, ["cls", "file"]),
    _fn("search_method", "Full code of every method or function with this name.", {"m": S}, ["m"]),
    _fn("search_method_in_class", "Full code of the method with this name in the given class.", {"m": S, "cls": S}, ["m", "cls"]),
    _fn("search_method_in_file", "Full code of methods or functions with this name in the given file.", {"m": S, "file": S}, ["m", "file"]),
    _fn("search_code", "Python lines containing this exact text, with 3 lines of context.", {"c": S}, ["c"]),
    _fn("search_code_in_file", "Lines containing this exact text in the given file, with 3 lines of context.", {"c": S, "file": S}, ["c", "file"]),
    _fn("search_docs", "Documentation lines (.rst/.txt/.md) containing this exact text, with 3 lines of context.", {"text": S}, ["text"]),
    _fn("get_code_around_line", "Numbered lines around a line of a file.", {"file": S, "line": I, "window": I}, ["file", "line"]),
    _fn("get_source", "Exact numbered lines start..end of a repository file, or of a script in the reproduction or "
        "scratch folder (give its full path).", {"file": S, "start": I, "end": I}, ["file", "start", "end"]),
    _fn("get_symbol", "One code entity by name: 'path/file.py::Class::method', 'path/file.py::function', 'Class.method' or 'Class'.", {"name": S}, ["name"]),
    _fn("get_file_tree", "Directories and source files under a directory (default: repository root).", {"dir": S, "depth": I}, []),
    _fn("get_file_skeleton", "Classes, functions and methods of a file with their line ranges.", {"file": S}, ["file"]),
    _fn("get_enclosing_scope", "The innermost function / class around a line of a file, with its range.", {"file": S, "line": I}, ["file", "line"]),
]
RUNTIME = [
    _fn("list_scripts", "List the reproduction scripts and the scripts you wrote.", {}, []),
    _fn("write_script", "Write a Python script into the scratch folder (not the repository). Returns its path.",
        {"name": S, "content": S}, ["name", "content"]),
    _fn("run_python", "Run a script (path) or a module (e.g. 'pytest') with arguments, in the repository's own Python "
        "environment, from the repository root. Returns exit code, stdout and stderr.",
        {"script": S, "module": S, "args": {"type": "array", "items": S}, "timeout": I}, []),
    _fn("trace_execution", "Run a script or module under the tracer and return what ran in repository code. "
        "mode=function: calls, callers, arguments, return values, exceptions (dynamic call graph). "
        "mode=line: executed lines of the target functions/files. mode=variable: like line, plus the values of the "
        "watched variables whenever they change. line/variable need functions or files. Values of non-basic objects "
        "are shown as <Type at 0x..> (repr is not called, so tracing does not change what the program does). "
        "Names are file::Class.method with Class = the class that defines the method. In function mode, calls made "
        "while modules are being imported are counted but not listed. RAISED marks an exception that may have been "
        "caught; UNCAUGHT marks one that ended the program. At each return, arguments that are objects or lists are "
        "checked again: 'changed in place' lists the ones the function modified (an object shows only its type, so a "
        "field changed inside it is not visible; lists, dicts and basic values are). state_functions (function "
        "mode): also show the local variables line by line inside these functions, while all other functions show "
        "calls only. dataflow (with line events: line/variable mode or state_functions): for each line, which line "
        "gave each local variable it reads its value (L15#23 = line 15, event 23; call = a parameter); local "
        "variables only, worked out from the source text.",
        {"mode": {"type": "string", "enum": ["function", "line", "variable"]}, "script": S, "module": S,
         "args": {"type": "array", "items": S},
         "files": {"type": "array", "items": S, "description": "repo-relative files to focus on"},
         "functions": {"type": "array", "items": S, "description": "names like 'filter' or 'QuerySet.filter'"},
         "watch": {"type": "array", "items": S}, "max_events": I, "timeout": I,
         "state_functions": {"type": "array", "items": S,
                             "description": "function mode: names whose local variables are shown line by line"},
         "dataflow": {"type": "boolean", "description": "link each local a line reads to the line that set it"}},
        ["mode"]),
]
EVIDENCE = [
    _fn("add_evidence", "Record exact lines of a file as evidence (the lines are copied by the tool).",
        {"file": S, "start_line": I, "end_line": I, "role": {"type": "string", "enum": list(ROLES)}, "note": S},
        ["file", "start_line", "end_line", "role", "note"]),
    _fn("add_tool_evidence", "Record an exact excerpt of an earlier tool result (by its id, e.g. C7) as evidence. "
        "Every line of the excerpt must appear in that result, in order. For results of run_python or "
        "trace_execution, also say what the run exercised: real_code = it called the repository's real functions "
        "on the path in question; simulated_logic = it re-created part of their logic (then give stands_in_for and "
        "why_not_real).",
        {"result_id": S, "excerpt": S, "role": {"type": "string", "enum": list(ROLES)}, "note": S,
         "exercises": {"type": "string", "enum": list(EXERCISES)},
         "stands_in_for": {"type": "string", "description": "simulated_logic only: the real function(s) re-created"},
         "why_not_real": {"type": "string", "description": "simulated_logic only: why the real path could not be run"}},
        ["result_id", "excerpt", "role", "note"]),
    _fn("finish", "Stop. Report what you observed (facts), what you suspect (hypotheses, each with the evidence ids "
        "that support or contradict it) and what is still unclear.",
        {"observed": S, "hypotheses": {"type": "array", "items": {"type": "object", "properties": {
            "statement": S, "supporting": {"type": "array", "items": S},
            "contradicting": {"type": "array", "items": S}}}},
         "unclear": S, "inconclusive": {"type": "boolean"}}, ["observed"]),
]
STRUCT_NAMES = {t["function"]["name"] for t in STRUCTURAL}
RUNTIME_NAMES = {t["function"]["name"] for t in RUNTIME}


def load_prompt() -> tuple:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user, hashlib.sha256(text.encode("utf-8")).hexdigest()


def clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n... [{len(text) - limit} characters omitted] ...\n{text[-half:]}"


def lines_in_order(excerpt: str, text: str) -> bool:
    """Every non-empty excerpt line occurs in text, in order (lines may be skipped, not edited)."""
    want = [l.strip() for l in excerpt.splitlines() if l.strip()]
    have = [l.strip() for l in text.splitlines()]
    i = 0
    for w in want:
        while i < len(have) and w not in have[i]:
            i += 1
        if i == len(have):
            return False
        i += 1
    return bool(want)


CONTROL_FLOW_EXC = {"GeneratorExit", "StopIteration", "StopAsyncIteration"}


def raised_summary(events: List[dict], limit: int = 20) -> List[str]:
    """Every exception raised in (or passing through) traced repo code, grouped by type and place.
    Needed because scripts often catch errors themselves, so nothing is uncaught and the event tail
    may not reach the raise."""
    groups: Dict[tuple, dict] = {}
    for e in events:
        if e.get("ev") != "exception" or e.get("phase") == "import":
            continue
        if e.get("type") in CONTROL_FLOW_EXC:      # Python's own loop/generator signalling, never an error
            continue
        k = (e.get("type"), e.get("fn"), e.get("line"))
        g = groups.get(k)
        if g is None:
            groups[k] = {"n": 1, "message": e.get("message")}
        else:
            g["n"] += 1
    if not groups:
        return []
    out = [f"exceptions raised in repo code ({len(groups)} distinct type/place; each raise or pass-through "
           f"counted; may have been caught; first-seen order):"]
    for (typ, fn, line), g in list(groups.items())[:limit]:
        out.append(f"  {typ} at {fn}:{line} x{g['n']}: {g['message']}")
    if len(groups) > limit:
        out.append(f"  ... {len(groups) - limit} more")
    return out


def _vals(d: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in d.items())


def state_lines(events: List[dict], fns: Optional[set], limit: int) -> List[str]:
    """Line events with changed locals / data-flow links, and returns / raises, of the given functions (all if
    None), last `limit` of them. Event ids are shown as L<line>#<id> (or call#<id> for parameters)."""
    idx = dict((e["id"], e) for e in events if "id" in e)

    def ref(i):
        e = idx.get(i)
        if e is None:
            return f"#{i}"
        return ("call" if e["ev"] == "call" else f"L{e['line']}") + f"#{i}"

    rows = [e for e in events if e.get("ev") in ("line", "return", "exception")
            and (fns is None or e.get("fn") in fns)
            and (e["ev"] != "line" or e.get("changed") or e.get("uses") or e.get("assigned"))][-limit:]
    out = []
    for e in rows:
        tag = f"{e['fn']}:{e['line']}" + (f"#{e['id']}" if "id" in e else "")
        if e["ev"] == "line":
            parts = [f"  {tag}"]
            if e.get("changed"):
                parts.append("before: " + _vals(e["changed"]))
            if e.get("assigned"):
                parts.append("got a new value at " + ", ".join(f"{k}<-{ref(v)}" for k, v in e["assigned"].items()))
            if e.get("uses"):
                parts.append("reads " + ", ".join(f"{k}<-{ref(v)}" if v is not None else k
                                                  for k, v in e["uses"].items()))
            out.append(" | ".join(parts))
        elif e["ev"] == "return":
            parts = [f"  {e['fn']} returns {e.get('value')}"]
            if e.get("changed"):
                parts.append("final: " + _vals(e["changed"]))
            if e.get("assigned"):
                parts.append("set by the last line: " + ", ".join(f"{k}<-{ref(v)}" for k, v in e["assigned"].items()))
            if e.get("args_changed"):
                parts.append("changed in place: " + _vals(e["args_changed"]))
            out.append(" | ".join(parts))
        else:
            out.append(f"  RAISED (may be caught) {e['type']} in {e['fn']}:{e['line']}: {e.get('message')}")
    return out


STATE_HEADER = ("(before: values just BEFORE that line runs; 'got a new value at' / 'reads x<-L15#23': the line, "
                "and event number, where the local got its value; call = a parameter)")


def compact_trace(summary: dict, events: List[dict], mode: str, limit_events: int = 80) -> str:
    out = [f"status: {summary.get('status')}  exit_code: {summary.get('exit_code')}  events: {summary.get('events')}"
           f"{'  (TRUNCATED at max_events)' if summary.get('truncated') else ''}  seconds: {summary.get('seconds')}"]
    if summary.get("uncaught_exception"):
        e = summary["uncaught_exception"]
        out.append(f"UNCAUGHT (ended the program) {e.get('type')}: {e.get('message')}")
        out.append("repo frames (outermost first): " + " -> ".join(e.get("repo_frames") or []))
    out += raised_summary(events)
    if mode == "function":
        fc = summary.get("functions_called_in_order") or []
        out.append(f"repo functions called outside imports ({summary.get('functions_called_total')} distinct; "
                   f"first-call order, count):")
        out += [f"  {k} x{n}" for k, n in fc[:120]]
        if len(fc) > 120:
            out.append(f"  ... {summary.get('functions_called_total', len(fc)) - 120} more (narrow with files/functions)")
        ni = summary.get("functions_called_during_imports_total")
        if ni:
            out.append(f"(+ {ni} distinct functions called only while modules/classes were being imported; not listed)")
        tail = [e for e in events if (e.get("ev") in ("call", "exception") or
                                      (e.get("ev") == "return" and e.get("args_changed")))
                and e.get("phase") != "import"][-limit_events:]
        out.append(f"last {len(tail)} call/raise/changed-in-place events (outside imports):")
        for e in tail:
            if e["ev"] == "call":
                args = ", ".join(f"{k}={v}" for k, v in (e.get("args") or {}).items())
                out.append(f"  {'  ' * min(e.get('depth', 0), 12)}call {e['fn']} ({args}) <- {e.get('caller')}")
            elif e["ev"] == "return":
                out.append(f"  {e['fn']} changed in place: {_vals(e['args_changed'])}")
            else:
                out.append(f"  RAISED (may be caught) {e['type']} in {e['fn']}:{e['line']}: {e.get('message')}")
        sf = set(e["fn"] for e in events if e.get("ev") == "line")
        if sf:
            out.append(f"inside {', '.join(sorted(sf))} line by line {STATE_HEADER}:")
            out += state_lines(events, sf, limit_events)
    else:
        for fn, lines in (summary.get("lines") or {}).items():
            out.append(f"{fn}: executed lines " + ", ".join(f"{l}" + (f"x{c}" if c > 1 else "") for l, c in lines))
        rows = state_lines(events, None, limit_events)
        if rows:
            out.append(f"value changes / links / returns {STATE_HEADER}:")
            out += rows
    out.append(summary.get("note", ""))
    return "\n".join(out)


class CodeAnalysisAgent:
    def __init__(self, *, executor, client: OpenRouterClient, rc: RoleConfig, cfg: dict, instance: dict,
                 reproduction: Optional[dict], scripts: List[str], hints: List[dict], benzi=None,
                 out_dir: Optional[Path] = None):
        self.ex, self.client, self.rc, self.cfg = executor, client, rc, cfg
        self.instance, self.reproduction, self.scripts, self.hints = instance, reproduction, scripts, hints
        self.benzi = benzi
        self.out_dir = out_dir
        self.version, self.system, self.template, self.prompt_sha = load_prompt()
        lock = (cfg.get("prompt_lock") or {}).get("agent_sha256")
        if lock and lock != self.prompt_sha:
            raise RuntimeError(f"prompts/agent.md changed: {self.prompt_sha} != locked {lock}")
        self.results: Dict[str, dict] = {}       # C-id -> {"tool", "args", "text"}
        self.seen_calls: Dict[str, str] = {}     # call key -> C-id
        self.evidence: List[dict] = []
        self.tool_log: List[dict] = []
        self.written: List[str] = []
        self.traces: List[dict] = []

    # ------------------------------------------------------------ tools
    def tools(self, searching: bool) -> List[dict]:
        t = list(EVIDENCE)
        if searching:
            t = STRUCTURAL + (self.benzi.openai_tools() if self.benzi else []) + RUNTIME + t
        return t

    def tool_groups_text(self) -> str:
        g = ["- Structural retrieval: " + ", ".join(sorted(STRUCT_NAMES))]
        if self.benzi:
            g.append("- Call graph and data flow (static analysis, Benzi): " + ", ".join(sorted(self.benzi.tools))
                     + ". Benzi's callers and call trees include only calls it could resolve statically; calls on "
                     "variables of unknown type may be missing (list_unresolved_calls shows those it could not "
                     "resolve) -- confirm with search_code or a trace. Where Benzi suggests execute_from, use "
                     "trace_execution (execute_from is not available).")
        else:
            g.append("- Call graph and data flow: not available in this run")
        g.append("- Runtime: " + ", ".join(sorted(RUNTIME_NAMES)))
        g.append("- Evidence and stopping: add_evidence, add_tool_evidence, finish")
        return "\n".join(g)

    def _acr(self, name: str, args: dict) -> str:
        b64 = base64.b64encode(json.dumps(args).encode()).decode()
        env = (f"ACR_ROOT={self.ex.repo_dir} ACR_INDEX={self.ex.tools_dir}/index.json "
               f"ACR_SHOW_LIMIT={self.cfg['show_limit']} ACR_MAX_LINES={self.cfg['max_lines_per_result']}")
        r = self.ex.run(f"{env} {self.ex.tools_python} {self.ex.tools_dir}/acr_tool.py {name} {b64}", timeout=120)
        return (r["stdout"] + (("\n" + r["stderr"]) if r["exit_code"] else "")).strip()

    def _target(self, args: dict) -> Optional[str]:
        if args.get("script") and args.get("module"):
            return None
        if args.get("script"):
            p = str(args["script"])
            if not p.startswith("/"):
                p = f"{self.ex.repo_dir}/{p}"
            return "--script " + shlex.quote(p)
        if args.get("module"):
            m = str(args["module"])
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", m):
                return None
            return "--module " + m
        return None

    def _run_python(self, args: dict) -> str:
        argv = " ".join(shlex.quote(str(x)) for x in (args.get("args") or []))
        timeout = min(int(args.get("timeout") or self.cfg["run_timeout"]), self.cfg["run_timeout_max"])
        if args.get("script") and not args.get("module"):
            p = str(args["script"])
            cmd = f"{self.ex.python} {shlex.quote(p)} {argv}"
        elif args.get("module") and not args.get("script") and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", str(args["module"])):
            cmd = f"{self.ex.python} -m {args['module']} {argv}"
        else:
            return "Error: give exactly one of script (a path) or module (a module name)."
        # repository root first on the import path (as the tracer does); a no-op when the repo is installed
        pp = f"PYTHONPATH={shlex.quote(self.ex.repo_dir)}${{PYTHONPATH:+:$PYTHONPATH}} "
        r = self.ex.run(self.ex.env_prefix + pp + f"timeout {timeout} " + cmd, timeout=timeout + 30)
        return (f"$ {cmd}\nexit code: {r['exit_code']}\n--- stdout ---\n{r['stdout']}\n--- stderr ---\n{r['stderr']}")

    def _trace(self, args: dict, cid: str) -> str:
        mode = args.get("mode", "function")
        if mode not in ("function", "line", "variable"):
            return "Error: mode must be function, line or variable."
        tgt = self._target(args)
        if tgt is None:
            return "Error: give exactly one of script (a path) or module (a module name)."
        files = ",".join(str(f) for f in (args.get("files") or []))
        funcs = ",".join(str(f) for f in (args.get("functions") or []))
        watch = ",".join(str(w) for w in (args.get("watch") or []))
        state = ",".join(str(f) for f in (args.get("state_functions") or []))
        dataflow = bool(args.get("dataflow"))
        if state and mode != "function":
            return "Error: state_functions is for function mode (line/variable mode already show lines)."
        if dataflow and mode == "function" and not state:
            return "Error: dataflow needs line events: line/variable mode, or state_functions in function mode."
        if mode in ("line", "variable") and not (files or funcs):
            return "Error: line and variable mode need files or functions."
        timeout = min(int(args.get("timeout") or self.cfg["trace_timeout"]), self.cfg["trace_timeout_max"])
        max_ev = min(int(args.get("max_events") or self.cfg["trace_max_events"]), self.cfg["trace_max_events_cap"])
        out = f"{self.ex.trace_dir}/{cid}.jsonl"
        argv = " ".join(shlex.quote(str(x)) for x in (args.get("args") or []))
        cmd = (f"{self.ex.python} {self.ex.tools_dir}/tracer.py --mode {mode} --out {out} --root {shlex.quote(self.ex.repo_dir)} "
               f"--max-events {max_ev} --timeout {timeout} --repr-len {self.cfg['trace_repr_len']} "
               + (f"--files {shlex.quote(files)} " if files else "")
               + (f"--functions {shlex.quote(funcs)} " if funcs else "")
               + (f"--watch {shlex.quote(watch)} " if watch else "")
               + (f"--state-functions {shlex.quote(state)} " if state else "")
               + ("--dataflow " if dataflow else "")
               + f"{tgt} -- {argv}")
        r = self.ex.run(self.ex.env_prefix + cmd, timeout=timeout + 60)
        stdout = r["stdout"]
        if "TRACE_SUMMARY:" not in stdout:
            return f"Tracer failed (exit {r['exit_code']}).\n--- stdout ---\n{clip(stdout, 3000)}\n--- stderr ---\n{clip(r['stderr'], 3000)}"
        prog_out, js = stdout.rsplit("TRACE_SUMMARY:", 1)
        summary = json.loads(js.strip().splitlines()[0])
        if summary.get("error"):
            return "Error: " + summary["error"]
        raw = self.ex.read_file(out) or ""
        events = []
        for line in raw.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        self.traces.append({"id": cid, "args": args, "summary": summary, "raw": raw})
        return ("--- program output (stdout) ---\n" + clip(prog_out.strip(), 2000) + "\n--- program stderr ---\n"
                + clip(r["stderr"].strip(), 2000) + "\n--- trace ---\n" + compact_trace(summary, events, mode))

    def _list_scripts(self) -> str:
        return "Reproduction scripts:\n" + ("\n".join(f"  {s}" for s in self.scripts) or "  (none)") + \
               "\nYour scripts:\n" + ("\n".join(f"  {s}" for s in self.written) or "  (none)")

    def _write_script(self, args: dict) -> str:
        name = str(args.get("name", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_\-]+\.py", name):
            return "Error: name must be a plain file name ending in .py (no folders)."
        path = f"{self.ex.work_dir}/{name}"
        self.ex.write_file(path, str(args.get("content", "")))
        if path not in self.written:
            self.written.append(path)
        return f"Written: {path}"

    def _get_source(self, args: dict) -> str:
        try:
            s, e = int(args.get("start")), int(args.get("end"))
        except (TypeError, ValueError):
            return "Error: start and end must be line numbers."
        if s < 1 or e < s:
            return f"Error: invalid line range {s}-{e} (need 1 <= start <= end)."
        f = str(args.get("file") or "")
        scratch = [d.rstrip("/") + "/" for d in (self.ex.repro_dir, self.ex.work_dir)]
        if any(f.startswith(d) for d in scratch):            # a reproduction or scratch script, not repo code
            src = self.ex.read_file(f)
            if src is None:
                return f"No file {f!r}."
            lines = src.splitlines()
            if s > len(lines):
                return f"Error: {f} has {len(lines)} lines."
            e = min(e, len(lines), s + self.cfg["max_lines_per_result"] - 1)
            return "\n".join(f"{f}:{i}| {lines[i - 1]}" for i in range(s, e + 1))
        text = self._acr("get_source", args)
        if not text.strip():
            return f"Error: lines {s}-{e} are past the end of {f!r}."
        return text

    def call_tool(self, name: str, args: dict) -> tuple:
        """Returns (result text for the model, C-id or None)."""
        if name in ("add_evidence", "add_tool_evidence", "finish"):
            return None, None
        key = json.dumps([name, args], sort_keys=True)
        if name != "write_script" and key in self.seen_calls:
            first = self.seen_calls[key]
            return f"Same call as {first}; see {first} for the result.", None
        cid = f"C{len(self.results) + 1}"
        started = time.time()
        if name == "get_source":
            text = self._get_source(args)
        elif name in STRUCT_NAMES:
            text = self._acr(name, args)
        elif self.benzi and name in self.benzi.tools:
            try:
                text = self.benzi.call(name, args)
            except Exception as e:
                text = f"Error: {e}"
        elif name == "run_python":
            text = self._run_python(args)
        elif name == "trace_execution":
            text = self._trace(args, cid)
        elif name == "list_scripts":
            text = self._list_scripts()
        elif name == "write_script":
            text = self._write_script(args)
        else:
            return f"Error: unknown tool {name!r}.", None
        self.results[cid] = {"tool": name, "args": args, "text": text}
        self.seen_calls[key] = cid
        self.tool_log.append({"id": cid, "tool": name, "args": args, "chars": len(text),
                              "seconds": round(time.time() - started, 1)})
        return f"[{cid}]\n" + clip(text, self.cfg["output_chars_to_model"]), cid

    # ------------------------------------------------------------ evidence
    def add_evidence(self, args: dict, rnd: int) -> str:
        try:
            s, e = int(args["start_line"]), int(args["end_line"])
        except (KeyError, TypeError, ValueError):
            return "Error: start_line and end_line must be integers."
        if args.get("role") not in ROLES:
            return f"Error: role must be one of {ROLES}."
        if e - s + 1 > self.cfg["max_evidence_lines"]:
            return f"Error: at most {self.cfg['max_evidence_lines']} lines per item."
        raw = self._acr("read_lines", {"file": str(args.get("file", "")), "start": s, "end": e})
        try:
            got = json.loads(raw)
        except json.JSONDecodeError:
            got = {"error": raw[:300]}
        if "error" in got:
            return f"Error: {got['error']}"
        for k in self.evidence:
            if k["kind"] == "code" and (k["file"], k["start_line"], k["end_line"]) == (got["file"], s, e):
                return f"Not added: duplicate of {k['id']}."
        item = {"id": f"E{len(self.evidence) + 1}", "kind": "code", "role": args["role"], "file": got["file"],
                "start_line": s, "end_line": e, "content": got["content"], "note": str(args.get("note", "")),
                "round": rnd}
        self.evidence.append(item)
        return f"Added as {item['id']} ({got['file']}:{s}-{e})."

    def add_tool_evidence(self, args: dict, rnd: int) -> str:
        rid = str(args.get("result_id", "")).strip().strip("[]")
        if rid not in self.results:
            return f"Error: no tool result {rid!r}."
        if args.get("role") not in ROLES:
            return f"Error: role must be one of {ROLES}."
        excerpt = str(args.get("excerpt", ""))
        if not lines_in_order(excerpt, self.results[rid]["text"]):
            return f"Error: the excerpt is not an exact excerpt of {rid} (every line must appear in it, in order)."
        r = self.results[rid]
        extra = {}
        if r["tool"] in RUNTIME_TOOLS:
            ex = args.get("exercises")
            if ex not in EXERCISES:
                return (f"Error: {rid} is a {r['tool']} result; give exercises = real_code (it called the real "
                        f"functions) or simulated_logic (it re-created their logic).")
            extra["exercises"] = ex
            if ex == "simulated_logic":
                sf, why = str(args.get("stands_in_for") or "").strip(), str(args.get("why_not_real") or "").strip()
                if not sf or not why:
                    return "Error: simulated_logic needs stands_in_for (the real function) and why_not_real."
                extra.update({"stands_in_for": sf, "why_not_real": why})
        item = {"id": f"E{len(self.evidence) + 1}", "kind": "tool_result", "role": args["role"],
                "result_id": rid, "tool": r["tool"], "tool_args": r["args"], "content": excerpt,
                "note": str(args.get("note", "")), "round": rnd, **extra}
        self.evidence.append(item)
        return f"Added as {item['id']} (excerpt of {rid}, {r['tool']})."

    # ------------------------------------------------------------ prompt
    def status_note(self, rounds: int) -> str:
        n_res = len(self.results)
        roles = [e["role"] for e in self.evidence]
        return (f"Status: round {rounds} of {self.cfg['max_rounds']}. {n_res} tool results so far (C1-C{n_res}); "
                f"{len(roles)} evidence items recorded ({roles.count('diagnostic')} diagnostic, "
                f"{roles.count('specification')} specification). Record evidence for what you have found so far "
                f"now, not at the end: add_evidence for lines of code, tests or docs; add_tool_evidence for "
                f"output of run_python or trace_execution.")

    def first_message(self) -> str:
        rep = self.reproduction
        if rep:
            lines = [f"Status: {rep.get('status')}", f"Summary: {rep.get('summary') or '(none)'}"]
            cmds = {c["index"]: c for c in rep.get("commands", [])}
            for o in rep.get("observations", []):
                if o.get("verified"):
                    lines.append(f"Observation (command: {cmds.get(o['command_index'], {}).get('command', '?')}):\n{o['excerpt']}")
            rep_text = "\n".join(lines)
        else:
            rep_text = "No reproduction report available."
        hints = "\n".join(
            f"- {h.get('file_path')}" + (f" :: {h['class_name']}" if h.get("class_name") else "")
            + (f" :: {h['method_name']}" if h.get("method_name") else "") for h in self.hints) or "(none)"
        return (self.template.replace("{TOOL_GROUPS}", self.tool_groups_text())
                .replace("{MAX_ROUNDS}", str(self.cfg["max_rounds"]))
                .replace("{ISSUE}", self.instance["problem_statement"])
                .replace("{REPRODUCTION}", rep_text)
                .replace("{SCRIPTS}", "\n".join(self.scripts) or "(none)")
                .replace("{HINTS}", hints))

    # ------------------------------------------------------------ loop
    def run(self) -> dict:
        messages = [{"role": "system", "content": self.system}, {"role": "user", "content": self.first_message()}]
        rounds = wrapup = no_tool = 0
        ended_by, report, llm_errors, turns = None, None, [], []
        final = False              # last turn: only finish offered, and the call is required
        forced_finish = False
        every = int(self.cfg.get("evidence_reminder_every") or 0)
        started = time.time()
        while ended_by is None:
            searching = rounds < self.cfg["max_rounds"] and not final
            if final:
                tools = [t for t in EVIDENCE if t["function"]["name"] == "finish"]
                choice = {"type": "function", "function": {"name": "finish"}}
            else:
                tools, choice = self.tools(searching), None
            turn = None
            for _ in range(self.cfg["llm_attempts"]):
                try:
                    kw = {"tool_choice": choice} if choice else {}
                    turn = self.client.chat_tools(messages, tools, self.rc, role="code_analysis",
                                                  prompt_hash=self.prompt_sha, **kw)
                    break
                except LLMError as e:
                    llm_errors.append(str(e)[:4000])
            if turn is None:
                ended_by = "llm_error"
                break
            messages.append(turn.message)
            names = [c["name"] for c in turn.tool_calls]
            turns.append({"round": rounds, "tools": names, "cached": turn.cached, "usage": turn.usage,
                          "served_provider": turn.served_provider, "seconds": turn.seconds,
                          "reasoning_chars": turn.reasoning_chars})
            if not turn.tool_calls and final:
                ended_by = "no_finish"
                break
            if not turn.tool_calls:
                no_tool += 1
                if no_tool >= self.cfg["max_no_tool_replies"]:
                    ended_by = "no_tool_calls"
                else:
                    messages.append({"role": "user", "content": "Use a tool, or call finish."})
                continue
            if searching and any(n not in ("add_evidence", "add_tool_evidence", "finish") for n in names):
                rounds += 1
            elif not searching and not final:
                wrapup += 1
            for call in turn.tool_calls:
                name = call["name"]
                try:
                    args = json.loads(call["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                if not isinstance(args, dict):
                    result = "Error: arguments are not a JSON object."
                elif name == "add_evidence":
                    result = self.add_evidence(args, rounds)
                elif name == "add_tool_evidence":
                    result = self.add_tool_evidence(args, rounds)
                elif name == "finish":
                    report = args
                    ended_by = "finish"
                    forced_finish = final
                    result = "Recorded."
                elif final:
                    result = "Error: only finish is allowed now."
                elif not searching:
                    result = "Error: rounds are used up. Record evidence, then call finish."
                else:
                    result, _ = self.call_tool(name, args)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            if (ended_by is None and searching and every and rounds < self.cfg["max_rounds"]
                    and rounds % every == 0 and any(n not in ("add_evidence", "add_tool_evidence") for n in names)):
                messages.append({"role": "user", "content": self.status_note(rounds)})
            if ended_by is None and searching and rounds >= self.cfg["max_rounds"]:
                messages.append({"role": "user", "content": "That was the last round for investigation tools. "
                                 "Record any remaining evidence, then call finish."})
            if ended_by is None and final:
                ended_by = "no_finish"
            elif ended_by is None and not searching and wrapup >= self.cfg["wrapup_turns"]:
                final = True
                messages.append({"role": "user", "content": "No turns are left for evidence. Call finish now."})
        t = self.client.totals
        return {
            "instance_id": self.instance["instance_id"], "ended_by": ended_by, "forced_finish": forced_finish,
            "rounds_used": rounds,
            "max_rounds": self.cfg["max_rounds"], "seconds": round(time.time() - started, 1),
            "evidence": self.evidence, "report_hidden": report, "tool_log": self.tool_log,
            "traces": [{k: v for k, v in tr.items() if k != "raw"} for tr in self.traces],
            "raw_traces": {tr["id"]: tr["raw"] for tr in self.traces},
            "turns": turns, "llm_errors": llm_errors, "messages": messages,
            "llm_totals": {k: v for k, v in t.__dict__.items()},
            "prompt_version": self.version, "prompt_sha256": self.prompt_sha,
            "benzi_tools": sorted(self.benzi.tools) if self.benzi else [],
        }
