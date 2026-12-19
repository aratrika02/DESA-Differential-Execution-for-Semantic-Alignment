"""Repository CodeGraph (OrcaLoca section 3.1 and appendix A).

Adapted from OrcaLoca's Orcar/search/build_graph.py (MIT, (c) 2025 Leo Yu).

Nodes: directory, file, class, function, method, global_variable.
Node ids (UIDs): "path/to/file.py", "path/to/file.py::Class", "path/to/file.py::Class::method",
"path/to/file.py::function". Directories use their relative path ("." is the root).
Edges (directed):
  contains    parent -> child (directory -> subdirectory/file, file -> class/function/global,
              class -> method)
  references  caller -> callee, for calls written as a plain name (foo(...)), resolved the way
              OrcaLoca does it (imports + closest-name match). Attribute calls (obj.foo()) are
              not resolved, as in OrcaLoca.

Inverted index: every name (file base name, class, function, method, global) that has MORE than
one definition, with where each definition lives. Used for disambiguation messages.

Differences from OrcaLoca (all recorded in README):
  - async functions are included (OrcaLoca visits FunctionDef only);
  - files that fail to parse are skipped and listed in `parse_failures` (OrcaLoca raises);
  - lookups use dictionaries instead of whole-graph DFS. Results are the same, because OrcaLoca
    only falls back to DFS for names that are unique (non-unique names hit the inverted index).
"""

from __future__ import annotations

import ast
import builtins
import difflib
import os
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

import networkx as nx

NO_PATH = 999999

# OrcaLoca's exclude list (path prefixes, relative to the repo root).
DEFAULT_EXCLUDE = [
    ".git/",
    "doc/",
    "requests/packages",
    "tests/",
    "testing/",
    "tests/regrtest_data",
    "tests/functional",
    "tests/roots",
    "sphinx/templates/latex",
    "tests/test_runner_apps/tagged/",
    "django/conf/app_template/",
    "sympy/polys/numberfields/resolvent_lookup.py",
]

_builtin_names = set(dir(builtins))


@dataclass(frozen=True)
class Loc:
    file_name: str      # repo-relative file path
    node_name: str      # UID
    start_line: int     # 1-based
    end_line: int


@dataclass(frozen=True)
class IndexValue:
    type: str           # file | class | function | method | global_variable
    file_path: str
    class_name: Optional[str] = None


class CodeGraph:
    def __init__(self, repo_path: str, exclude: Iterable[str] = DEFAULT_EXCLUDE):
        self.repo_path = os.path.abspath(repo_path)
        self.exclude = list(exclude)
        self.graph = nx.DiGraph()
        self._index: Dict[str, List[IndexValue]] = defaultdict(list)  # all names, before pruning
        self.inverted_index: Dict[str, List[IndexValue]] = {}
        self.function_definitions: Dict[str, List[str]] = defaultdict(list)
        self.parse_failures: List[str] = []
        self._trees: Dict[str, ast.AST] = {}
        self._build()
        self._reverse = self.graph.reverse(copy=False)

    # ---------------------------------------------------------------- build
    def _excluded(self, rel: str) -> bool:
        return any(rel.startswith(p) for p in self.exclude)

    def _add_node(self, uid: str, ntype: str, signature=None, docstring=None, loc=None):
        self.graph.add_node(uid, type=ntype, signature=signature, docstring=docstring, loc=loc)

    def _build(self) -> None:
        for root, dirs, files in os.walk(self.repo_path):
            dir_rel = os.path.relpath(root, self.repo_path)
            if dir_rel != "." and self._excluded(dir_rel):
                dirs[:] = []
                continue
            if dir_rel not in self.graph:
                self._add_node(dir_rel, "directory", loc=Loc(dir_rel, dir_rel, 0, 0))
            keep = []
            for d in sorted(dirs):
                sub = os.path.normpath(os.path.join(dir_rel, d))
                if d == ".git" or self._excluded(sub) or self._excluded(sub + "/"):
                    continue
                keep.append(d)
            dirs[:] = keep
            for d in dirs:
                sub = os.path.normpath(os.path.join(dir_rel, d))
                self._add_node(sub, "directory", loc=Loc(sub, sub, 0, 0))
                self.graph.add_edge(dir_rel, sub, edge_type="contains")
            for f in sorted(files):
                if not f.endswith(".py"):
                    continue
                rel = os.path.normpath(os.path.join(dir_rel, f))
                if self._excluded(rel):
                    continue
                path = os.path.join(root, f)
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    src = fh.read()
                try:
                    tree = ast.parse(src)
                except (SyntaxError, ValueError):
                    self.parse_failures.append(rel)
                    continue
                n_lines = len(src.splitlines())
                self._add_node(rel, "file", loc=Loc(rel, rel, 1, n_lines))
                self.graph.add_edge(dir_rel, rel, edge_type="contains")
                self._index[f].append(IndexValue("file", rel))
                _DefVisitor(self, rel).visit(tree)
                self._trees[rel] = tree
        for rel, tree in self._trees.items():
            _RefVisitor(self, rel).visit(tree)
        self._trees = {}
        self.inverted_index = {k: v for k, v in self._index.items() if len(v) > 1}

    # ---------------------------------------------------------------- queries
    def exists(self, uid: Optional[str]) -> bool:
        return uid is not None and uid in self.graph

    def node(self, uid: str) -> dict:
        return self.graph.nodes[uid]

    def loc(self, uid: str) -> Optional[Loc]:
        return self.graph.nodes[uid]["loc"] if uid in self.graph else None

    def ntype(self, uid: str) -> Optional[str]:
        return self.graph.nodes[uid]["type"] if uid in self.graph else None

    def children(self, uid: str, types: Iterable[str] | None = None) -> List[str]:
        out = []
        for c in self.graph.successors(uid):
            if self.graph.edges[uid, c].get("edge_type") != "contains":
                continue
            if types is None or self.graph.nodes[c]["type"] in types:
                out.append(c)
        return out

    def all_definitions(self, name: str) -> List[IndexValue]:
        """Every definition of a name (also unique ones)."""
        return list(self._index.get(name, []))

    def code(self, loc: Loc) -> str:
        path = os.path.join(self.repo_path, loc.file_name)
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
        return "".join(lines[loc.start_line - 1: loc.end_line])

    def stats(self) -> dict:
        types = defaultdict(int)
        for _, d in self.graph.nodes(data=True):
            types[d["type"]] += 1
        edges = defaultdict(int)
        for _, _, d in self.graph.edges(data=True):
            edges[d.get("edge_type")] += 1
        return {"nodes": dict(types), "edges": dict(edges),
                "ambiguous_names": len(self.inverted_index),
                "parse_failures": list(self.parse_failures)}

    # distances (section 3.4): min of the two directed shortest paths
    def hops(self, a: str, b: str) -> int:
        best = NO_PATH
        for g, s, t in ((self.graph, a, b), (self.graph, b, a)):
            try:
                best = min(best, nx.shortest_path_length(g, s, t))
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                pass
        return best

    def hops_from(self, target: str) -> Dict[str, int]:
        """For every node x: min(d(x -> target), d(target -> x)). Two BFS runs."""
        fwd = nx.single_source_shortest_path_length(self.graph, target)       # target -> x
        back = nx.single_source_shortest_path_length(self._reverse, target)   # x -> target
        out = dict(back)
        for k, v in fwd.items():
            if v < out.get(k, NO_PATH):
                out[k] = v
        return out

    # file tree (OrcaLoca get_file_tree)
    def file_tree(self, name: Optional[str] = None, max_depth: Optional[int] = None) -> str:
        start = "."
        if name is not None:
            name = os.path.normpath(name)
            if name not in self.graph:
                return f"Error: Node '{name}' does not exist in the graph"
            if self.ntype(name) != "directory":
                return f"Error: Node '{name}' is not a directory"
            start = name

        def traverse(node, prefix="", depth=0):
            if max_depth is not None and depth > max_depth:
                return []
            files = sorted((c for c in self.children(node, ("file",))), key=lambda n: n.split("/")[-1])
            dirs = sorted((c for c in self.children(node, ("directory",))), key=lambda n: n.split("/")[-1])
            lines = []
            if files:
                lines.append(prefix + ("├── " if dirs else "└── ")
                             + " | ".join(f.split("/")[-1] for f in files))
            for i, d in enumerate(dirs):
                last = i == len(dirs) - 1
                lines.append(prefix + ("└── " if last else "├── ") + d.split("/")[-1])
                lines.extend(traverse(d, prefix + ("    " if last else "│   "), depth + 1))
            return lines

        return "\n".join([start] + traverse(start))


class _DefVisitor(ast.NodeVisitor):
    def __init__(self, g: CodeGraph, file_rel: str):
        self.g = g
        self.file = file_rel
        self.cls: Optional[str] = None      # UID of the enclosing class
        self.func: Optional[str] = None

    def _visit_func(self, node):
        name = node.name
        args = [a.arg for a in node.args.args]
        signature = f"{name}({', '.join(args)})"
        uid = f"{self.file}::{name}" if self.cls is None else f"{self.cls}::{name}"
        if self.cls is None:
            self.g._index[name].append(IndexValue("function", self.file))
        else:
            self.g._index[name].append(IndexValue("method", self.file, self.cls.split("::")[-1]))
        self.g.function_definitions[name].append(uid)
        ntype = "function" if self.cls is None else "method"
        self.g._add_node(uid, ntype, signature, ast.get_docstring(node),
                         Loc(self.file, uid, node.lineno, node.end_lineno))
        self.g.graph.add_edge(self.cls or self.file, uid, edge_type="contains")
        prev = self.func
        self.func = uid
        self.generic_visit(node)
        self.func = prev

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_ClassDef(self, node):
        uid = f"{self.file}::{node.name}"
        self.g._index[node.name].append(IndexValue("class", self.file))
        self.g._add_node(uid, "class", node.name, ast.get_docstring(node),
                         Loc(self.file, uid, node.lineno, node.end_lineno))
        self.g.graph.add_edge(self.file, uid, edge_type="contains")
        prev = self.cls
        self.cls = uid
        self.generic_visit(node)
        self.cls = prev

    def visit_Assign(self, node):
        if self.cls is None and self.func is None:
            for t in node.targets:
                if isinstance(t, ast.Name):
                    uid = f"{self.file}::{t.id}"
                    self.g._index[t.id].append(IndexValue("global_variable", self.file))
                    self.g._add_node(uid, "global_variable", t.id, None,
                                     Loc(self.file, uid, node.lineno, node.end_lineno))
                    self.g.graph.add_edge(self.file, uid, edge_type="contains")
        self.generic_visit(node)


class _RefVisitor(ast.NodeVisitor):
    """caller -> callee edges for plain-name calls (OrcaLoca FunctionReferenceVisitor)."""

    def __init__(self, g: CodeGraph, file_rel: str):
        self.g = g
        self.file = file_rel
        self.cls: Optional[str] = None
        self.func: Optional[str] = None
        self.imports: Dict[str, str] = {}

    def visit_Import(self, node):
        for a in node.names:
            self.imports[a.asname or a.name] = a.name

    def visit_ImportFrom(self, node):
        mod = node.module or ""
        for a in node.names:
            self.imports[a.asname or a.name] = f"{mod}.{a.name}"

    def _visit_func(self, node):
        # OrcaLoca uses the innermost class name only; nested-class methods therefore may not
        # match a node, and their calls are then skipped (the edge needs an existing caller).
        self.func = (f"{self.file}::{node.name}" if self.cls is None
                     else f"{self.file}::{self.cls}::{node.name}")
        self.generic_visit(node)
        self.func = None

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_ClassDef(self, node):
        prev = self.cls
        self.cls = node.name
        self.generic_visit(node)
        self.cls = prev

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            name = node.func.id
            if name not in _builtin_names and name in self.g.function_definitions:
                candidates = self.g.function_definitions[name]
                if name in self.imports:
                    parts = self.imports[name].split(".")
                    key = f"{'/'.join(parts[:-1])}::{parts[-1]}"
                else:
                    key = self.file
                match = difflib.get_close_matches(key, candidates, n=1, cutoff=0.0)
                caller = self.func
                if match and caller and caller in self.g.graph:
                    self.g.graph.add_edge(caller, match[0], edge_type="references")
        self.generic_visit(node)
