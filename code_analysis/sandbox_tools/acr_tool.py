"""AutoCodeRover-style code search, run INSIDE the sandbox (stdlib only).

Copied from experiment-3/stage_a/sandbox_tools/acr_tool.py (unchanged APIs) for the Stage 2 code
analysis agent, with five additions (plan, Module 2):
  get_source(file, start, end)       -> exact numbered line range
  get_symbol(name)                   -> one code entity by qualified name: "path/file.py::Class::method",
                                        "path/file.py::function", "Class.method" or "Class"
  get_file_tree(dir, depth)          -> directories and source files under dir
  get_file_skeleton(file)            -> classes / functions / methods of a file with line ranges
  get_enclosing_scope(file, line)    -> innermost function / class around a line, with its range

APIs from AutoCodeRover (Zhang et al., 2024, Table 1):
  search_class(cls)                  -> class signature (class header + method def lines)
  search_class_in_file(cls, file)    -> class signature
  search_method(m)                   -> method/function implementation
  search_method_in_class(m, cls)     -> method implementation
  search_method_in_file(m, file)     -> method/function implementation
  search_code(c)                     -> snippet with +/- 3 lines (Python files)
  search_code_in_file(c, file)       -> snippet with +/- 3 lines
Additions for this experiment (handoff: documentation, exact line ranges):
  search_docs(text)                  -> snippet with +/- 3 lines in .rst/.txt/.md files
  get_code_around_line(file, line, window) -> numbered lines around a line
  read_lines(file, start, end)       -> exact numbered lines (used for evidence)

    python acr_tool.py build
    python acr_tool.py <api> <base64-json-args>
Output lines are numbered "path:line| text" so the agent can cite exact ranges.
"""

import ast
import base64
import json
import os
import sys

ROOT = os.environ.get("ACR_ROOT", "/testbed")
INDEX = os.environ.get("ACR_INDEX", "/tmp/acr/index.json")
SHOW = int(os.environ.get("ACR_SHOW_LIMIT", "5"))
MAX_LINES = int(os.environ.get("ACR_MAX_LINES", "300"))
DOC_EXT = (".rst", ".txt", ".md")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".tox", "build", "dist"}


def walk(exts):
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.endswith(".egg-info"))
        for f in sorted(files):
            if f.endswith(exts):
                yield os.path.relpath(os.path.join(d, f), ROOT)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as h:
        return h.read().splitlines()


def numbered(rel, start, end, src=None):
    src = src if src is not None else read(rel)
    start, end = max(1, start), min(len(src), end)
    out = [f"{rel}:{i}| {src[i - 1]}" for i in range(start, end + 1)]
    if len(out) > MAX_LINES:
        out = out[:MAX_LINES] + [f"... [{len(out) - MAX_LINES} more lines; use read_lines for a narrower range]"]
    return "\n".join(out)


def build():
    classes, funcs, failed = [], [], []
    for rel in walk((".py",)):
        try:
            tree = ast.parse("\n".join(read(rel)))
        except (SyntaxError, ValueError):
            failed.append(rel)
            continue

        def start_of(n):
            return min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", [])])

        def header_end(n):
            return max(n.lineno, n.body[0].lineno - 1) if n.body else n.lineno

        def visit(body, cls=None):
            for n in body:
                if isinstance(n, ast.ClassDef):
                    methods = [m for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
                    classes.append({"name": n.name, "file": rel, "start": start_of(n), "end": n.end_lineno,
                                    "header": [n.lineno, header_end(n)],
                                    "methods": [[start_of(m), header_end(m)] for m in methods]})
                    visit(n.body, n.name)
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    funcs.append({"name": n.name, "cls": cls, "file": rel,
                                  "start": start_of(n), "end": n.end_lineno})
        visit(tree.body)
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    with open(INDEX, "w") as h:
        json.dump({"classes": classes, "funcs": funcs, "failed": failed}, h)
    print(f"indexed {len(classes)} classes, {len(funcs)} functions; {len(failed)} files not parsed")


def index():
    with open(INDEX) as h:
        return json.load(h)


def file_match(rel, f):
    f = f.strip().lstrip("./")
    return rel == f or rel.endswith("/" + f)


def show(items, render, what):
    if not items:
        return f"No {what} found."
    parts = [f"Found {len(items)} {what}."]
    for it in items[:SHOW]:
        parts.append(render(it))
    if len(items) > SHOW:
        rest = ", ".join(f"{it['file']}:{it.get('start', it.get('line'))}" for it in items[SHOW:SHOW + 30])
        parts.append(f"Not shown ({len(items) - SHOW}): {rest}. Narrow the search (e.g. *_in_file / *_in_class).")
    return "\n\n".join(parts)


def class_sig(c):
    src = read(c["file"])
    out = [numbered(c["file"], c["header"][0], c["header"][1], src)]
    for s, e in c["methods"]:
        out.append(numbered(c["file"], s, e, src))
    return f"Class signature ({c['file']}:{c['start']}-{c['end']}):\n" + "\n".join(out)


def func_code(f):
    label = f"{f['cls']}.{f['name']}" if f["cls"] else f["name"]
    return f"{label} ({f['file']}:{f['start']}-{f['end']}):\n" + numbered(f["file"], f["start"], f["end"])


def text_hits(text, exts, file=None):
    hits = []
    for rel in walk(exts):
        if file and not file_match(rel, file):
            continue
        for i, line in enumerate(read(rel), 1):
            if text in line:
                hits.append({"file": rel, "line": i})
    return hits


def snippet(h):
    return numbered(h["file"], h["line"] - 3, h["line"] + 3)


def _skeleton_entries(rel):
    """[(depth, kind, qualname, start, end, header_line)] for a file, in source order."""
    src = read(rel)
    tree = ast.parse("\n".join(src))
    out = []

    def visit(body, prefix, depth, parent_kind):
        for n in body:
            if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if isinstance(n, ast.ClassDef):
                    kind = "class"
                else:
                    kind = "method" if parent_kind == "class" else "function"
                q = prefix + "." + n.name if prefix else n.name
                start = min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", [])])
                out.append((depth, kind, q, start, n.end_lineno, src[n.lineno - 1].strip()))
                visit(n.body, q, depth + 1, kind)
    visit(tree.body, "", 0, None)
    return out


def _find_file(f):
    return [r for r in walk((".py",) + DOC_EXT) if file_match(r, f)]


def get_symbol(name, ix):
    name = name.strip()
    if "::" in name:
        parts = name.split("::")
        rel, rest = parts[0], parts[1:]
        if len(rest) == 1:
            hits = [f for f in ix["funcs"] if f["name"] == rest[0] and f["cls"] is None and file_match(f["file"], rel)]
            if hits:
                return show(hits, func_code, f"functions named {rest[0]!r} in {rel!r}")
            hits = [c for c in ix["classes"] if c["name"] == rest[0] and file_match(c["file"], rel)]
            return show(hits, class_sig, f"classes named {rest[0]!r} in {rel!r}")
        cls, m = rest[-2], rest[-1]
        hits = [f for f in ix["funcs"] if f["name"] == m and f["cls"] == cls and file_match(f["file"], rel)]
        return show(hits, func_code, f"methods named {m!r} in class {cls!r} in {rel!r}")
    parts = name.split(".")
    if len(parts) >= 2:
        cls, m = parts[-2], parts[-1]
        hits = [f for f in ix["funcs"] if f["name"] == m and f["cls"] == cls]
        if hits:
            return show(hits, func_code, f"methods named {m!r} in class {cls!r}")
        hits = [f for f in ix["funcs"] if f["name"] == m and f["cls"] is None
                and f["file"].replace("/", ".").endswith(".".join(parts[:-1]) + ".py")]
        if hits:
            return show(hits, func_code, f"functions named {m!r} in module {'.'.join(parts[:-1])!r}")
        return f"No symbol {name!r} found."
    hits = [c for c in ix["classes"] if c["name"] == name]
    if hits:
        return show(hits, class_sig, f"classes named {name!r}")
    return show([f for f in ix["funcs"] if f["name"] == name], func_code, f"functions/methods named {name!r}")


def get_file_tree(d, depth):
    d = (d or "").strip().strip("/")
    base = os.path.normpath(os.path.join(ROOT, d)) if d else ROOT
    if not base.startswith(os.path.normpath(ROOT)) or not os.path.isdir(base):
        return f"No directory {d!r}."
    lines, n = [], 0
    for cur, dirs, files in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.endswith(".egg-info"))
        rel = os.path.relpath(cur, ROOT)
        level = 0 if cur == base else os.path.relpath(cur, base).count(os.sep) + 1
        if level > depth:
            dirs[:] = []
            continue
        shown = [f for f in sorted(files) if f.endswith((".py",) + DOC_EXT)]
        lines.append("  " * level + (rel if level == 0 else os.path.basename(cur)) + "/"
                     + (("  [" + " | ".join(shown[:40]) + (" ..." if len(shown) > 40 else "") + "]") if shown else ""))
        n += 1
        if n >= MAX_LINES:
            lines.append("... [truncated; ask for a narrower directory or smaller depth]")
            break
    return "\n".join(lines)


def get_file_skeleton(f):
    files = [r for r in _find_file(f) if r.endswith(".py")]
    if not files:
        return f"No Python file matching {f!r}."
    out = []
    for rel in files[:SHOW]:
        try:
            ents = _skeleton_entries(rel)
        except (SyntaxError, ValueError):
            out.append(f"{rel}: could not be parsed")
            continue
        body = [f"{'  ' * dep}{kind} {q}  [{rel}:{s}-{e}]  {hdr}" for dep, kind, q, s, e, hdr in ents]
        if len(body) > MAX_LINES:
            body = body[:MAX_LINES] + [f"... [{len(body) - MAX_LINES} more entries]"]
        out.append(f"Skeleton of {rel} ({len(read(rel))} lines):\n" + "\n".join(body))
    return "\n\n".join(out)


def get_enclosing_scope(f, line):
    files = [r for r in _find_file(f) if r.endswith(".py")]
    if not files:
        return f"No Python file matching {f!r}."
    rel = files[0]
    line = int(line)
    try:
        ents = _skeleton_entries(rel)
    except (SyntaxError, ValueError):
        return f"{rel}: could not be parsed"
    inside = [e for e in ents if e[3] <= line <= e[4]]
    if not inside:
        return f"{rel}:{line} is at module level (not inside a class or function)."
    chain = " > ".join(f"{k} {q} [{s}-{e}]" for _, k, q, s, e, _ in inside)
    dep, kind, q, s, e, hdr = inside[-1]
    return f"{rel}:{line} is inside: {chain}\nInnermost: {kind} {q} ({rel}:{s}-{e})\n{numbered(rel, s, min(e, s + 4))}"



def api(name, a):
    ix = None if name in ("search_code", "search_code_in_file", "search_docs", "get_code_around_line",
                          "read_lines", "get_source", "get_file_tree", "get_file_skeleton",
                          "get_enclosing_scope") else index()
    if name == "search_class":
        return show([c for c in ix["classes"] if c["name"] == a["cls"]], class_sig, f"classes named {a['cls']!r}")
    if name == "search_class_in_file":
        return show([c for c in ix["classes"] if c["name"] == a["cls"] and file_match(c["file"], a["file"])],
                    class_sig, f"classes named {a['cls']!r} in {a['file']!r}")
    if name == "search_method":
        return show([f for f in ix["funcs"] if f["name"] == a["m"]], func_code, f"methods/functions named {a['m']!r}")
    if name == "search_method_in_class":
        return show([f for f in ix["funcs"] if f["name"] == a["m"] and f["cls"] == a["cls"]],
                    func_code, f"methods named {a['m']!r} in class {a['cls']!r}")
    if name == "search_method_in_file":
        return show([f for f in ix["funcs"] if f["name"] == a["m"] and file_match(f["file"], a["file"])],
                    func_code, f"methods/functions named {a['m']!r} in {a['file']!r}")
    if name == "search_code":
        return show(text_hits(a["c"], (".py",)), snippet, f"code matches for {a['c']!r}")
    if name == "search_code_in_file":
        return show(text_hits(a["c"], (".py",), a["file"]), snippet, f"code matches for {a['c']!r} in {a['file']!r}")
    if name == "search_docs":
        return show(text_hits(a["text"], DOC_EXT), snippet, f"documentation matches for {a['text']!r}")
    if name == "get_code_around_line":
        files = [r for r in walk((".py",) + DOC_EXT) if file_match(r, a["file"])]
        if not files:
            return f"No file matching {a['file']!r}."
        w = int(a.get("window", 10))
        return "\n\n".join(numbered(r, int(a["line"]) - w, int(a["line"]) + w) for r in files[:SHOW])
    if name == "read_lines":
        rel = a["file"].strip().lstrip("./")
        path = os.path.normpath(os.path.join(ROOT, rel))
        if not path.startswith(os.path.normpath(ROOT) + os.sep) or "/.git/" in path + "/" or not os.path.isfile(path):
            return json.dumps({"error": f"no such file in the repository: {a['file']!r}"})
        src = read(rel)
        s, e = int(a["start"]), int(a["end"])
        if not 1 <= s <= e <= len(src):
            return json.dumps({"error": f"line range {s}-{e} outside 1-{len(src)}"})
        return json.dumps({"file": rel, "start": s, "end": e, "content": "\n".join(src[s - 1:e])})
    if name == "get_source":
        files = _find_file(a["file"])
        if not files:
            return f"No file matching {a['file']!r}."
        return "\n\n".join(numbered(r, int(a["start"]), int(a["end"])) for r in files[:SHOW])
    if name == "get_symbol":
        return get_symbol(a["name"], ix)
    if name == "get_file_tree":
        return get_file_tree(a.get("dir", ""), int(a.get("depth", 2)))
    if name == "get_file_skeleton":
        return get_file_skeleton(a["file"])
    if name == "get_enclosing_scope":
        return get_enclosing_scope(a["file"], a["line"])
    return f"Unknown API {name!r}."


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build()
    else:
        args = json.loads(base64.b64decode(sys.argv[2]).decode()) if len(sys.argv) > 2 else {}
        try:
            print(api(sys.argv[1], args))
        except KeyError as exc:
            print(f"Missing argument {exc} for {sys.argv[1]}.")
