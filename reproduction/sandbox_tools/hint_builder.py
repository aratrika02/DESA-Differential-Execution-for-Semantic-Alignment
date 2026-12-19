"""Hints for fault localization from a trace of the reproduction script (runs in the sandbox; Python 3.6+,
standard library only). Rule C (owner, 2026-12-12; our own rule, not OrcaLoca's):
  1. exception chain: repository functions the reported exception passed through, raise point first. The
     reported exception = an exception type named in the issue text; the LAST such chain in the trace (the
     one the script ended on). Skipped when no exception type of the trace is named in the issue.
  2. issue names: traced functions whose name (method or function, or Class.method) appears as a word in
     the issue text (dunder names and names shorter than 4 characters skipped), first-call order.
  3. BM25: the remaining traced functions ranked by word overlap of their name (weighted 3x), file path and
     source with the issue text; top ones fill the list up to K.
usage: python hint_builder.py TRACE.jsonl ISSUE.txt REPO_ROOT K   -> last line "HINTS:" + JSON
"""
import ast
import json
import math
import os
import re
import sys

STOP = set("self cls none true false return def class if else elif for in is not and or the a an of to be "
           "this that it with as from import raise try except pass".split())
CONTROL = {"GeneratorExit", "StopIteration", "StopAsyncIteration"}


def words(text):
    out = []
    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text):
        for p in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+", tok):
            p = p.lower()
            if len(p) > 1 and p not in STOP:
                out.append(p)
    return out


def split_key(key):
    path, _, qual = key.partition("::")
    if "." in qual:
        cls, name = qual.rsplit(".", 1)
    else:
        cls, name = "", qual
    return path, cls, name


def read_trace(path):
    calls, order, chains = {}, [], []
    cur, prev = None, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            ev = e.get("ev")
            if ev == "call" and e.get("phase") != "import":
                k = e["fn"]
                if k not in calls:
                    calls[k] = e.get("line")
                    order.append(k)
            if ev == "exception" and e.get("type") not in CONTROL:
                sig = (e.get("type"), e.get("message"))
                if cur is not None and prev in ("exception", "return") and cur["sig"] == sig:
                    if e["fn"] not in cur["functions"]:
                        cur["functions"].append(e["fn"])
                else:
                    cur = {"sig": sig, "type": e.get("type"), "message": e.get("message"), "functions": [e["fn"]]}
                    chains.append(cur)
            elif ev not in ("return",):
                cur = None if ev != "exception" else cur
            prev = ev
    return calls, order, chains


def fn_source(root, key, line, cache):
    path, cls, name = split_key(key)
    full = os.path.join(root, path)
    if full not in cache:
        try:
            src = open(full, encoding="utf-8", errors="replace").read()
            cache[full] = (src.splitlines(), ast.parse(src))
        except Exception:
            cache[full] = None
    if not cache[full] or not line:
        return ""
    lines, tree = cache[full]
    best = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            end = getattr(node, "end_lineno", None) or (node.body[-1].lineno + 1)
            if start <= line <= end and (best is None or start >= best[0]):
                best = (start, end)
    if best is None:
        return ""
    return "\n".join(lines[best[0] - 1: min(best[1], best[0] + 300)])


def main():
    trace, issue_file, root, k = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    issue = open(issue_file, encoding="utf-8", errors="replace").read()
    calls, order, chains = read_trace(trace)
    hints, seen, notes = [], set(), {}

    def add(key, source, score=None):
        if key in seen or len(hints) >= k:
            return
        seen.add(key)
        path, cls, name = split_key(key)
        h = {"keyword": name, "file_path": path, "class_name": cls, "source": source, "trace_key": key}
        if score is not None:
            h["score"] = round(score, 3)
        hints.append(h)

    named = [c for c in chains if c["type"] and re.search(r"\b%s\b" % re.escape(c["type"]), issue)]
    notes["exception_types_in_trace"] = sorted({c["type"] for c in chains})
    if named:
        ch = named[-1]
        notes["exception_chain"] = {"type": ch["type"], "message": ch["message"], "functions": ch["functions"]}
        for key in ch["functions"]:
            add(key, "exception_chain")
    for key in order:
        path, cls, name = split_key(key)
        if name.startswith("__") or len(name) < 4:
            continue
        if re.search(r"\b%s\b" % re.escape(name), issue) or (cls and (cls + "." + name) in issue):
            add(key, "issue_name")
    rest = [key for key in order if key not in seen]
    if rest and len(hints) < k:
        cache, docs = {}, []
        for key in rest:
            path, cls, name = split_key(key)
            docs.append(words(cls + " " + name) * 3 + words(path) + words(fn_source(root, key, calls[key], cache)))
        q = set(words(issue))
        n = len(docs)
        avg = sum(len(d) for d in docs) / float(n) or 1.0
        df = {}
        for d in docs:
            for w in set(d):
                df[w] = df.get(w, 0) + 1
        scored = []
        for key, d in zip(rest, docs):
            tf = {}
            for w in d:
                tf[w] = tf.get(w, 0) + 1
            s = 0.0
            for w in q:
                if w in tf:
                    idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                    s += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * len(d) / avg))
            scored.append((s, key))
        scored.sort(key=lambda x: -x[0])
        for s, key in scored:
            if s > 0:
                add(key, "bm25", s)
    notes["traced_functions"] = len(order)
    print("HINTS:" + json.dumps({"hints": hints, "notes": notes}))


if __name__ == "__main__":
    main()
