"""Focus functions for the DESA path check (runs inside the sandbox; Python 3.6+). Patch-blind: it only reads
the buggy repository.

Input JSON (argv[2]): {"named": [{"file", "class", "method"}], "ranges": [{"file", "start", "end"}]}
  named:  functions given by name (fault localization)
  ranges: file line ranges (Stage 2 evidence); every innermost def that overlaps the range
Output one line: FOCUS:{"focus": ["file::Qual", ...], "missing": [...]}
Qual is Class.method / function / outer.inner (no "<locals>"), as the tracer writes it.
usage: python focus_functions.py REPO_ROOT INPUT.json"""
import ast
import json
import os
import sys


def defs(tree):
    """[(qual, start, end)] for every function def, end = last line of its body."""
    out = []

    def last_line(node):
        return max(getattr(n, "lineno", node.lineno) for n in ast.walk(node))

    def walk(node, prefix):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = prefix + ch.name
                start = min([ch.lineno] + [d.lineno for d in ch.decorator_list])
                out.append((q, start, last_line(ch)))
                walk(ch, q + ".")
            elif isinstance(ch, ast.ClassDef):
                walk(ch, prefix + ch.name + ".")
            else:
                walk(ch, prefix)
    walk(tree, "")
    return out


def main():
    root, spec = sys.argv[1], json.load(open(sys.argv[2]))
    cache, focus, missing = {}, [], []

    def file_defs(rel):
        if rel not in cache:
            p = os.path.join(root, rel)
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    cache[rel] = defs(ast.parse(fh.read()))
            except (OSError, SyntaxError, ValueError):
                cache[rel] = None
        return cache[rel]

    def add(key):
        if key not in focus:
            focus.append(key)

    for n in spec.get("named") or []:
        rel, cls, meth = n.get("file"), n.get("class"), n.get("method")
        ds = file_defs(rel) if rel and rel.endswith(".py") else None
        if not ds or not meth:
            missing.append(n)
            continue
        want = (cls + "." + meth) if cls else meth
        hits = [q for q, _, _ in ds if q == want or q.endswith("." + want)]
        if not hits:
            missing.append(n)
        for q in hits:
            add(rel + "::" + q)
    for r in spec.get("ranges") or []:
        rel, s, e = r.get("file"), r.get("start"), r.get("end")
        ds = file_defs(rel) if rel and rel.endswith(".py") else None
        if not ds or s is None:
            continue
        e = e if e is not None else s
        over = [(q, a, b) for q, a, b in ds if a <= e and b >= s]
        inner = [d for d in over if not any(o is not d and o[1] >= d[1] and o[2] <= d[2] and o[0].startswith(d[0] + ".")
                                            for o in over)]
        for q, _, _ in inner:
            add(rel + "::" + q)
    sys.stdout.write("FOCUS:" + json.dumps({"focus": focus, "missing": missing}) + "\n")


if __name__ == "__main__":
    main()
