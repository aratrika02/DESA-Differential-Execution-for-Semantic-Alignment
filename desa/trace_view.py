"""Readable, gold-free views of phase-2 traces for the tier-2 reviewer (decisions 2026-12-12).

Buggy vs candidate only (never gold). Per test: results, then the two traces aligned as unified-diff hunks:
context lines " ", buggy lines "-", candidate lines "+", call path in the "@@" header. Stretches with the same
path AND the same values fold into one line with an id (e.g. T3.F2) that expand() opens. Every differing line is
shown. Rendering: a call tree (indent = depth); inside focus functions every line that ran, with its source text
(buggy numbering L<n>; +<n> = a line the candidate patch added, at candidate line n) and the locals that changed;
calls of non-focus functions whose subtree reaches no focus function are one line (arguments, result, number of
calls inside). Equality uses the FULL values (canonical JSON); the display is shortened, and where two lines look
the same but differ deeper, the line carries "Δ <field paths>". Values that differ between the two traced runs of
the same version are noise: shown as <varies> and never counted as a difference. Temp paths become <tmp>.

  python -m desa.trace_view --instance-id ID [--test T3] [--callgraph]
"""
import argparse
import ast
import difflib
import gzip
import json
import re
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional

from desa.generate import ROOT, load_cfg
from desa.key_check import judge_test
from desa.patches import to_base

VERS = ("buggy", "candidate")
ADDR = re.compile(r"0x[0-9a-fA-F]+")
TMP = re.compile(r"/tmp/(?:tmp|pytest-)[\w./-]*?(?=[/'\"\s,)\]}]|$)")
DROP = {"_thread_ident", "close_at", "@id", "@ref", "t"}
VARIES = "<varies>"


def canon(v) -> str:
    def walk(o):
        if isinstance(o, dict):
            return {k: walk(x) for k, x in o.items() if k not in DROP}
        if isinstance(o, list):
            return [walk(x) for x in o]
        if isinstance(o, str):
            return TMP.sub("<tmp>", ADDR.sub("0x", o))
        return o
    return json.dumps(walk(v), sort_keys=True, default=str)


def short(v, depth=0, n=90) -> str:
    if isinstance(v, dict):
        if "@function" in v:
            s = "fn " + str(v["@function"]).split(".")[-1]
        else:
            t = v.get("@type")
            items = [(k, x) for k, x in v.items() if not k.startswith("@") and k not in DROP]
            if depth >= 2:
                s = f"{t}(…{len(items)})" if t else "{…}"
            else:
                inner = ", ".join(f"{k}={short(x, depth + 1, 40)}" for k, x in items[:6]) + (", …" if len(items) > 6 else "")
                s = f"{t}({inner})" if t else "{" + inner + "}"
    elif isinstance(v, list):
        s = "[" + ", ".join(short(x, depth + 1, 30) for x in v[:6]) + (", …" if len(v) > 6 else "") + "]"
    elif isinstance(v, str):
        s = json.dumps(TMP.sub("<tmp>", ADDR.sub("0x", v)))
    else:
        s = json.dumps(v, default=str)
    return s if len(s) <= n else s[:n] + "…"


def keydiff(a, b, path="") -> List[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k in DROP or k == "@more":
                continue
            if k not in a or k not in b:
                missing = a if k not in a else b
                if "@more" in missing:          # the snapshot hit its field cap: absent from the record, not the object
                    continue
                out.append(f"{path}.{k} (only {'candidate' if k not in a else 'buggy'})")
            else:
                out += keydiff(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += keydiff(x, y, f"{path}[{i}]")
        return out
    return [] if canon(a) == canon(b) else [path or "value"]


def load_events(p: Path) -> Optional[list]:
    if not p.exists():
        return None
    out = []
    with gzip.open(p, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


class Line:
    __slots__ = ("text", "key", "ev", "path", "raw")

    def __init__(self, text, key, ev, path, raw=None):
        self.text, self.key, self.ev, self.path, self.raw = text, key, ev, path, raw


class TraceStore:
    def __init__(self, iid: str, run: Optional[str] = None, cfg=None, gold_free: bool = True, show_keys: bool = False):
        self.cfg = cfg or load_cfg()
        self.iid = iid
        self.show_keys = show_keys      # answer keys and their verdicts in test headers (off for the reviewer)
        base = ROOT / self.cfg["paths"]["phase2_out"] / iid
        self.dir = base / (run or (base / "latest.txt").read_text(encoding="utf-8").strip())
        self.meta = json.loads((self.dir / "focus.json").read_text(encoding="utf-8"))
        if gold_free:      # tier 2: the suite's focus (gold-free) + the candidate's changed functions; never gold's
            ch = self.meta["changed"]["candidate"]
            self.focus = set(self.meta.get("suite_focus") or []) | set(ch["base"]) | set(ch["patched"])
        else:
            self.focus = set(self.meta["focus"])
        sp = Path(self.meta["suite"])
        self.suite = json.loads((sp if sp.is_absolute() else ROOT / sp).read_text(encoding="utf-8"))
        self.tests = {x["id"]: x for x in self.suite["inputs"]}
        self.res = {v: json.loads((self.dir / f"{v}.json").read_text(encoding="utf-8")) for v in VERS}
        self.maps = {v: self.res[v].get("line_map") or {} for v in VERS}
        self.work = ROOT / self.cfg["paths"].get("work", "work") / iid
        self._src: Dict[tuple, List[str]] = {}
        self._ev: Dict[tuple, list] = {}
        self._noise: Dict[tuple, set] = {}
        self._lines: Dict[tuple, List[Line]] = {}
        self.folds: Dict[str, tuple] = {}
        self.recur: Dict[str, Dict[str, int]] = {}

    # ---------------- sources (buggy tree / candidate tree; never gold)
    def src_lines(self, version: str, file: str) -> List[str]:
        k = (version, file)
        if k not in self._src:
            p = self.work / ("base" if version == "buggy" else "candidate") / file
            try:
                self._src[k] = p.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                self._src[k] = []
        return self._src[k]

    def code(self, version, fn, n) -> str:
        lines = self.src_lines(version, fn.split("::", 1)[0])
        return lines[n - 1].strip() if n and 0 < n <= len(lines) else ""

    def label(self, version, fn, n) -> str:
        if version == "buggy":
            return f"L{n}"
        b = to_base(self.maps[version], fn.split("::", 1)[0], n)
        return f"L{b}" if b is not None else f"+{n}"

    # ---------------- events and noise
    def events(self, test, version, run=1) -> list:
        k = (test, version, run)
        if k not in self._ev:
            name = f"{test}.jsonl.gz" if run == 1 else f"{test}__{run}.jsonl.gz"
            self._ev[k] = load_events(self.dir / "traces" / version / name) or []
        return self._ev[k]

    def noise(self, test, version) -> set:
        """Event indices whose content differs between the two traced runs (same version)."""
        k = (test, version)
        if k not in self._noise:
            a, b = self.events(test, version, 1), self.events(test, version, 2)
            sig = lambda e: (e.get("ev"), e.get("fn"), e.get("line"))
            if not b:
                self._noise[k] = set()
            elif [sig(e) for e in a] != [sig(e) for e in b]:
                self._noise[k] = {"PATH"} | {i for i, (x, y) in enumerate(zip(a, b)) if sig(x) != sig(y) or canon(x) != canon(y)}
            else:
                self._noise[k] = {i for i, (x, y) in enumerate(zip(a, b)) if canon(x) != canon(y)}
            self._ev.pop((test, version, 2), None)
        return self._noise[k]

    # ---------------- rendering
    def lines(self, test, version, focus_only=False) -> List[Line]:
        """focus_only: drop calls whose subtree reaches no focus function (instead of one summary line each)."""
        k = (test, version, focus_only)
        if k in self._lines:
            return self._lines[k]
        ev, noisy = self.events(test, version), self.noise(test, version)
        nodes, stack, roots = [], [], []
        for i, e in enumerate(ev):
            kind = e.get("ev")
            if kind == "call":
                nd = {"call": i, "ret": None, "kids": [], "focus": e.get("fn") in self.focus, "n": 1}
                (stack[-1]["kids"] if stack else roots).append(nd)
                stack.append(nd)
            elif kind == "return":
                if stack:
                    nd = stack.pop()
                    nd["ret"] = i
            elif stack:
                stack[-1]["kids"].append(i)
        def mark(nd):
            for c in nd["kids"]:
                if isinstance(c, dict):
                    mark(c)
                    nd["focus"] = nd["focus"] or c["focus"]
                    nd["n"] += c["n"]
        for r in roots:
            mark(r)
        out: List[Line] = []

        def val(i, v):
            return VARIES if i in noisy else v

        def emit(nd, depth, path):
            c = ev[nd["call"]]
            fn = c.get("fn", "")
            name = fn.split("::", 1)[-1]
            args = {a: x for a, x in (c.get("args") or {}).items() if a != "self"}
            ret = ev[nd["ret"]] if nd["ret"] is not None else None
            ind = "  " * depth
            argtxt = ", ".join("%s=%s" % (a, short(val(nd["call"], x))) for a, x in args.items())
            if not nd["focus"] and focus_only:
                return
            if not nd["focus"]:
                rv = val(nd["ret"], ret.get("value")) if ret else "<no return>"
                inside = f"  [{nd['n'] - 1} calls inside]" if nd["n"] > 1 else ""
                txt = f"{ind}▸ {name}({argtxt}) = {short(rv)}{inside}"
                key = canon([fn, val(nd["call"], args), rv, nd["n"]])
                out.append(Line(txt, key, nd["call"], path, {"args": args, "ret": rv}))
                return
            txt = f"{ind}▸ {name}({argtxt})"
            out.append(Line(txt, canon(["call", fn, val(nd["call"], args)]), nd["call"], path, {"args": args}))
            p2 = path + [name]
            for kid in nd["kids"]:
                if isinstance(kid, dict):
                    emit(kid, depth + 1, p2)
                    continue
                e = ev[kid]
                if e.get("ev") == "line" and fn in self.focus:
                    n = e.get("line")
                    ch = {a: x for a, x in (e.get("changed") or {}).items() if a != "self"}
                    chv = val(kid, ch)
                    lab = self.label(version, fn, n)
                    shown = ("   | " + ", ".join(f"{a}={short(x, 1, 70)}" for a, x in chv.items())) if isinstance(chv, dict) and chv else ("   | <varies>" if chv == VARIES else "")
                    out.append(Line(f"{ind}  {lab:>6}  {self.code(version, fn, n)[:80]}{shown}",
                                    canon(["line", fn, lab if lab.startswith("L") else "+" + self.code(version, fn, n), chv]), kid, p2, {"changed": ch}))
                elif e.get("ev") == "exception":
                    out.append(Line(f"{ind}  ! {e.get('type')}: {str(e.get('message'))[:80]}",
                                    canon(["exc", fn, e.get("type"), e.get("message")]), kid, p2))
            if ret is not None:
                rv = val(nd["ret"], ret.get("value"))
                ac = val(nd["ret"], ret.get("args_changed"))
                extra = f"   changed in place: {short(ac, 1, 100)}" if ac else ""
                out.append(Line(f"{ind}◂ {name} = {short(rv)}{extra}", canon(["ret", fn, rv, ac]), nd["ret"], path, {"ret": rv, "args_changed": ac}))
        for r in roots:
            emit(r, 0, [])
        self._lines[k] = out
        return out

    def release(self, test=None):
        """Drop cached events and rendered lines (of one test, or all) to save memory; folds stay valid (re-rendering
        is deterministic). Noise sets are kept."""
        for cache in (self._ev, self._lines):
            for k in [k for k in cache if test is None or k[0] == test]:
                cache.pop(k, None)

    # ---------------- per-test aligned diff
    def header(self, test) -> str:
        x = self.tests[test]
        obs = {v: self.res[v]["inputs"][test]["runs"][0].get("observations") for v in VERS}
        ex = {v: self.res[v]["inputs"][test]["runs"][0].get("exit_code") for v in VERS}
        h = [f"### {test} [{x.get('role')}] {x.get('title', '')} ({x.get('category')})"]
        if x.get("category") == "reproduction":
            out = {v: (self.res[v]["inputs"][test]["runs"][0].get("stdout") or "").strip().splitlines()[-1:] for v in VERS}
            h.append(f"reproduction script. last output line: buggy {out['buggy']} | candidate {out['candidate']}")
        elif self.show_keys:      # off for the tier-2 reviewer (owner, 2026-12-13: keep the deterministic key judgement separate)
            for e in x.get("expectations") or []:
                h.append(f"key {e['id']} {e['kind']} on '{e['obs']}': on_fix {json.dumps(e.get('on_fix'))}"
                         + (f", on_buggy {json.dumps(e.get('on_buggy'))}" if e.get("on_buggy") else "") + f"  ({e.get('note', '')})")
            kc = judge_test(dict(x), {"runs": self.res["candidate"]["inputs"][test]["runs"]})
            h.append("candidate vs keys: " + "; ".join(f"{c['id']} {'holds' if c['verdict'] == 'ok' else 'FAILS'}" for c in kc.get("checks") or []))
        h.append(f"observations buggy (exit {ex['buggy']}): {short(obs['buggy'], 0, 600)}")
        h.append(f"observations candidate (exit {ex['candidate']}): {short(obs['candidate'], 0, 600)}")
        nz = {v: self.noise(test, v) for v in VERS}
        if any("PATH" in n for n in nz.values()):
            h.append("note: the path itself differs between two runs of the same version (" + ", ".join(v for v in VERS if "PATH" in nz[v]) + "); path differences there may be noise")
        return "\n".join(h)

    def diff(self, test, ctx=2, fold_min=3, focus_only=False) -> List[str]:
        A, B = self.lines(test, "buggy", focus_only), self.lines(test, "candidate", focus_only)
        sm = difflib.SequenceMatcher(None, [l.key for l in A], [l.key for l in B], autojunk=False)
        out, nf = [], 0
        ops = sm.get_opcodes()
        for oi, (tag, i1, i2, j1, j2) in enumerate(ops):
            if tag == "equal":
                n = i2 - i1
                head = ctx if oi > 0 else 0
                tail = ctx if oi < len(ops) - 1 else 0
                if n <= head + tail + fold_min:
                    out += [" " + A[i].text for i in range(i1, i2)]
                    continue
                out += [" " + A[i].text for i in range(i1, i1 + head)]
                nf += 1
                fid = f"{test}.{'G' if focus_only else 'F'}{nf}"
                self.folds[fid] = (test, i1 + head, i2 - tail, j1 + head, j2 - tail, focus_only)
                fns = list(OrderedDict.fromkeys(A[i].text.strip().split("(")[0].lstrip("▸◂ ") for i in range(i1 + head, i2 - tail)
                                                if A[i].text.strip().startswith("▸")))[:5]
                out.append(f" ≡ {fid}: {n - head - tail} identical lines" + (f" ({', '.join(fns)}{', …' if len(fns) == 5 else ''})" if fns else ""))
                out += [" " + A[i].text for i in range(i2 - tail, i2)]
            else:
                where = (A[i1].path if i1 < len(A) else (B[j1].path if j1 < len(B) else []))
                out.append(f"@@ {test} · {' > '.join(where[-3:]) or 'top level'} @@")
                pairs = []
                if tag == "replace" and (i2 - i1) == (j2 - j1):
                    pairs = [(A[i], B[j]) for i, j in zip(range(i1, i2), range(j1, j2))]
                for i in range(i1, i2):
                    out.append("-" + A[i].text)
                for jdx, j in enumerate(range(j1, j2)):
                    t = "+" + B[j].text
                    if pairs:
                        a, b = pairs[jdx]
                        if a.text == b.text and a.raw is not None and b.raw is not None:
                            d = keydiff(a.raw, b.raw)
                            for pth in d:
                                g = re.sub(r"\[\d+\]", "[]", pth.split(".", 2)[-1] if pth.count(".") > 1 else pth)
                                self.recur.setdefault(test, {})[g] = self.recur.setdefault(test, {}).get(g, 0) + 1
                            if d:
                                t += "   Δ " + ", ".join(d[:4])
                    out.append(t)
        return out

    def show_test(self, test, page=1, page_lines=220, view="auto") -> str:
        """view: full | focus | auto (focus-only when the full diff is longer than one page or the path is noisy)."""
        d = self.diff(test)
        noisy_path = any("PATH" in self.noise(test, v) for v in VERS)
        note = ""
        if view == "focus" or (view == "auto" and (len(d) > page_lines or noisy_path)):
            full_n = len(d)
            d = self.diff(test, focus_only=True)
            note = (f"[focus-only view: calls that reach no focus function are left out ({full_n} lines in the full view: "
                    f"show_test('{test}', view='full'))]")
        if not any(l.startswith(("-", "+")) for l in d):
            body = [f"identical path and values on buggy and candidate ({len(self.lines(test, 'buggy'))} lines)"] + d[:3]
        else:
            body = d
        if note:
            body = [note] + body
        rec = sorted((self.recur.get(test) or {}).items(), key=lambda kv: -kv[1])[:5]
        if rec and sum(n for _, n in rec) >= 10:
            body = [("[recurring value differences in this test (field: lines where it is the only visible change): "
                     + ", ".join(f"{p}: {n}" for p, n in rec) + "]")] + body
        pages = max(1, -(-len(body) // page_lines))
        chunk = body[(page - 1) * page_lines: page * page_lines]
        more = (f"\n… page {page} of {pages}; show_test('{test}', page={page + 1}" + (f", view='{view}'" if view != "auto" else "") + ") for more") if page < pages else ""
        return self.header(test) + "\n" + "\n".join(chunk) + more

    def expand(self, fid) -> str:
        if fid not in self.folds:
            return f"unknown fold {fid!r} (show the test first)"
        test, i1, i2, j1, j2, fo = self.folds[fid]
        A = self.lines(test, "buggy", fo)
        return f"{fid}: {i2 - i1} lines, the same on buggy and candidate\n" + "\n".join(" " + A[i].text for i in range(i1, i2))

    # ---------------- instance-level call graph diff (focus edges)
    def callgraph(self) -> str:
        if getattr(self, "_cg", None):
            return self._cg
        cnt = {v: {} for v in VERS}
        plus = {}
        for t in self.tests:
            keep = any(k[0] == t for k in self._ev)
            for v in VERS:
                for e in self.events(t, v):
                    if e.get("ev") == "call" and e.get("caller"):
                        caller = e["caller"].rsplit(":", 1)[0]
                        if caller in self.focus or e.get("fn") in self.focus:
                            k = (caller.split("::")[-1], e["fn"].split("::")[-1])
                            cnt[v][k] = cnt[v].get(k, 0) + 1
                    if v == "candidate" and e.get("ev") == "line" and e.get("fn") in self.focus and self.label(v, e["fn"], e.get("line")).startswith("+"):
                        plus.setdefault(e["fn"].split("::")[-1], set()).add(t)
            if not keep:
                self.release(t)
        keys = sorted(set(cnt["buggy"]) | set(cnt["candidate"]))
        diff = [k for k in keys if cnt["buggy"].get(k, 0) != cnt["candidate"].get(k, 0)]
        same = [k for k in keys if k not in diff]
        out = ["call graph over all tests, edges touching focus functions (calls on buggy / candidate):"]
        out += [f"  {a} → {b}   {cnt['buggy'].get((a, b), 0)} / {cnt['candidate'].get((a, b), 0)}   DIFFERS" for a, b in diff]
        out += [f"  {a} → {b}   {cnt['buggy'].get((a, b), 0)} / {cnt['candidate'].get((a, b), 0)}" for a, b in same[:60]]
        if len(same) > 60:
            out.append(f"  … {len(same) - 60} more edges with equal counts")
        out.append("candidate patch lines run in: " + ("; ".join(f"{f} (tests {', '.join(sorted(ts))})" for f, ts in plus.items()) or "no test"))
        self._cg = "\n".join(out)
        return self._cg

    # ---------------- lookups
    def raw_events(self, test, version, start, end) -> str:
        ev, noisy = self.events(test, version), self.noise(test, version)
        out = []
        for i in range(max(0, start), min(len(ev), end + 1, start + 20)):
            e = {k: v for k, v in ev[i].items() if k not in ("t",)}
            out.append(f"#{i}{' (varies between runs)' if i in noisy else ''} " + TMP.sub("<tmp>", json.dumps(e, default=str))[:4000])
        return "\n".join(out) or "no events in that range"

    def find(self, test, version, fn=None, text=None, limit=40) -> str:
        out = []
        for l in self.lines(test, version):
            if fn and fn not in l.text.split("(")[0]:
                continue
            if text and text not in l.text and text not in l.key:
                continue
            out.append(f"#{l.ev} {l.text.strip()}")
            if len(out) >= limit:
                out.append("… more; narrow the search")
                break
        return "\n".join(out) or "nothing found"

    def source(self, version, fn) -> str:
        file, _, qual = fn.partition("::")
        lines = self.src_lines(version, file)
        if not lines:
            return f"no source for {file} on {version}"
        try:
            tree = ast.parse("\n".join(lines))
        except SyntaxError:
            return f"could not parse {file}"
        hits = []

        def walk(node, prefix):
            for ch in ast.iter_child_nodes(node):
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    q = prefix + ch.name
                    if q == qual or q.endswith("." + qual):
                        hits.append(ch)
                    walk(ch, q + ".")
        walk(tree, "")
        if not hits:
            return f"{qual} not found in {file} on {version}"
        out = []
        for h in hits[:2]:
            s = min([h.lineno] + [d.lineno for d in getattr(h, "decorator_list", [])])
            e = max(getattr(x, "lineno", s) for x in ast.walk(h))
            for n in range(s, e + 1):
                lab = self.label(version, fn, n) if version == "candidate" else f"L{n}"
                out.append(f"{lab:>6}  {lines[n - 1]}")
        return f"{version} {fn}:\n" + "\n".join(out)

    def slice(self, test, version, event, var=None, max_depth=8) -> str:
        """Where the values used at a line (or passed into a call) came from: dataflow links of local variables,
        followed backwards, across calls into the caller. Attributes (self.x) and the test script are not linked."""
        ev = self.events(test, version)
        frames, stack, info = [], [], {}
        for i, e in enumerate(ev):
            k = e.get("ev")
            if k == "call":
                pl = frames[stack[-1]]["last"] if stack else None
                frames.append({"fn": e.get("fn", ""), "loc": dict(e.get("args") or {}), "caller_line": pl, "last": None})
                stack.append(len(frames) - 1)
                if "id" in e:
                    info[e["id"]] = ("call", stack[-1], i)
            elif k == "line" and stack:
                fr = frames[stack[-1]]
                fr["loc"].update(e.get("changed") or {})
                if "id" in e:
                    info[e["id"]] = ("line", stack[-1], i, dict(fr["loc"]))
                fr["last"] = (i, e.get("id"))
            elif k == "return" and stack:
                stack.pop()
        e0 = ev[event] if 0 <= event < len(ev) else None
        if e0 is None:
            return "no such event"
        start = e0.get("id")
        if e0.get("ev") == "call":
            for j in range(event - 1, -1, -1):
                if ev[j].get("ev") == "line" and ev[j].get("fn") == (e0.get("caller") or "").rsplit(":", 1)[0]:
                    start = ev[j].get("id")
                    break
        out, seen = [], set()

        def walk(eid, depth, only=None):
            if eid is None or eid in seen or eid not in info or depth > max_depth:
                return
            seen.add(eid)
            x = info[eid]
            if x[0] == "call":
                fr = frames[x[1]]
                out.append("  " * depth + f"↑ parameter of {fr['fn'].split('::')[-1]}, passed in by:")
                cl = fr["caller_line"]
                if cl is None:
                    out.append("  " * (depth + 1) + "the test script (not traced)")
                else:
                    walk(cl[1], depth + 1)
                return
            _, fi, i, loc = x
            e = ev[i]
            fn = frames[fi]["fn"]
            out.append("  " * depth + f"#{i} {fn.split('::')[-1]} {self.label(version, fn, e.get('line'))}: {self.code(version, fn, e.get('line'))[:90]}")
            for v, tid in (e.get("uses") or {}).items():
                if v == "self" or (only and v != only):
                    continue
                out.append("  " * (depth + 1) + f"uses {v} = {short(loc.get(v), 1, 90)}")
                walk(tid, depth + 2)
        walk(start, 0, var)
        return "\n".join(out) or "no data-flow links at this event (only lines inside focus functions carry them)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--test")
    ap.add_argument("--callgraph", action="store_true")
    a = ap.parse_args()
    ts = TraceStore(a.instance_id)
    if a.callgraph:
        print(ts.callgraph())
    for t in ([a.test] if a.test else list(ts.tests)):
        print(ts.show_test(t))
        print()


if __name__ == "__main__":
    main()
