"""Search APIs over the CodeGraph (OrcaLoca appendix B).

Adapted from OrcaLoca's Orcar/search/search_tool.py (MIT, (c) 2025 Leo Yu). Same six tools,
same thresholds (file skeleton above 200 lines, class skeleton above 100 lines), same
disambiguation messages, same per-call history ("frames") that the scheduler and the
context manager read.
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .codegraph import CodeGraph, Loc

FILE_SKELETON_LINES = 200
CLASS_SKELETON_LINES = 100


@dataclass
class Frame:
    search_action: str
    search_input: str
    search_query: Optional[str]   # UID when the result is a code entity
    query_type: str               # file | class | method | function | global_variable |
                                  # disambiguation | source_code | file_tree
    file_path: str
    is_skeleton: bool


# Tool descriptions shown to the LLM (OrcaLoca docstrings, appendix B).
TOOL_SPECS = [
    {
        "name": "search_file_contents",
        "args": {"file_name": "str", "directory_path": "str | None = None"},
        "doc": ("API to search the file skeleton. If you want to see the structure of the file, "
                "including class and function signatures. Be sure to call search_class and "
                "search_method_in_class to get the detailed information.\n"
                "Args:\n  file_name (str): The file name to search. Usage: search_file_contents(\"example.py\"). "
                "Do not include the path, only the file name.\n"
                "  directory_path (str): The directory path to search. Usage: "
                "search_file_contents(\"example.py\", \"path/to/directory\")\n"
                "Returns:\n  str: If file contents exceed 200 lines, we will return the file skeleton, a string "
                "that contains the file path and the file skeleton. Otherwise, we will return the file path "
                "and the file contents."),
    },
    {
        "name": "search_source_code",
        "args": {"file_path": "str", "source_code": "str"},
        "doc": ("API to search the source code in the file. If you want to search the code snippet in the file.\n"
                "Args:\n  file_path (str): The file path to search.\n  source_code (str): The source code to search.\n"
                "Returns:\n  str: The file path and the related function/class code snippet. "
                "If not found, return the error message."),
    },
    {
        "name": "search_class",
        "args": {"class_name": "str", "file_path": "str | None = None"},
        "doc": ("API to search the class in the given repo.\n"
                "Args:\n  class_name (str): The class name to search.\n"
                "  file_path (str): The file path to search. If you could make sure the file path, please "
                "provide it to avoid ambiguity. Leave it as None if you are not sure about the file path.\n"
                "  Usage: search_class(\"ModelChoiceField\") or search_class(\"ModelChoiceField\", \"django/forms/models.py\")\n"
                "Returns:\n  str: The file path and the class content. If the content exceeds 100 lines, we will "
                "use class skeleton. If not found, return the error message. If multiple classes are found, "
                "return the disambiguation message. Please call search_method_in_class to get detailed "
                "information of the method after skeleton search. If the methods don't have docstrings, please "
                "make sure use search_method_in_class to get the method signature."),
    },
    {
        "name": "search_method_in_class",
        "args": {"class_name": "str", "method_name": "str", "file_path": "str | None = None"},
        "doc": ("API to search the method of the class in the given repo. Don't try to use this API until "
                "you have already tried search_class to get the class info.\n"
                "Args:\n  class_name (str): The class name to search.\n  method_name (str): The method name "
                "within the class.\n  file_path (str): The file path to search. If you could make sure the file "
                "path, please provide it to avoid ambiguity. Leave it as None if you are not sure about the "
                "file path.\n  Usage: search_method_in_class(\"ModelChoiceField\", \"to_python\") or "
                "search_method_in_class(\"ModelChoiceField\", \"to_python\", \"django/forms/models.py\")\n"
                "Returns:\n  str: The file path and the method code snippet. If not found, return the error "
                "message. If multiple methods are found, return the disambiguation message."),
    },
    {
        "name": "search_callable",
        "args": {"query_name": "str", "file_path": "str | None = None"},
        "doc": ("API to search the callable definition in the given repo. If you are not sure about the "
                "query type, please use this API. The query can be a function, class, method or global variable.\n"
                "Args:\n  query_name (str): The query to search. The format should be only the name.\n"
                "  file_path (str): The file path to search. If you could make sure the file path, please "
                "provide it to avoid ambiguity. Leave it as None if you are not sure about the file path.\n"
                "  Usage: search_callable(\"ModelChoiceField\") or search_callable(\"ModelChoiceField\", "
                "\"django/forms/models.py\")\n"
                "Returns:\n  str: The file path and the code snippet. If not found, return the error message. "
                "If multiple matches are found, return the disambiguation message."),
    },
    {
        "name": "search_file_tree",
        "args": {"name": "str | None = None", "max_depth": "int | None = None"},
        "doc": ("API to search the file tree in the knowledge graph.\n"
                "Args:\n  name (str): The name of the node to start the tree from. It is a directory name. "
                "If None, starts from root.\n  max_depth (int): The maximum depth to traverse. If None, "
                "traverses entire tree."),
    },
]
TOOL_NAMES = {t["name"] for t in TOOL_SPECS}
REQUIRED_ARGS = {
    "search_file_contents": {"file_name"},
    "search_source_code": {"file_path", "source_code"},
    "search_class": {"class_name"},
    "search_method_in_class": {"class_name", "method_name"},
    "search_callable": {"query_name"},
    "search_file_tree": set(),
}


def tool_descriptions() -> str:
    out = []
    for t in TOOL_SPECS:
        args = ", ".join(f"{k}: {v}" for k, v in t["args"].items())
        out.append(f"> Tool Name: {t['name']}\nTool Description: {t['name']}({args})\n{t['doc']}\n")
    return "\n".join(out)


def search_input_of(action: str, args: dict) -> str:
    """OrcaLoca SearchActionStep.get_search_input."""
    if action == "search_class":
        return f"{args['file_path']}::{args['class_name']}" if "file_path" in args else args["class_name"]
    if action == "search_method_in_class":
        if "file_path" in args:
            return f"{args['file_path']}::{args['class_name']}::{args['method_name']}"
        return f"{args['class_name']}::{args['method_name']}"
    if action == "search_callable":
        return f"{args['file_path']}::{args['query_name']}" if "file_path" in args else args["query_name"]
    if action == "search_file_contents":
        if "directory_path" in args:
            return f"{args['directory_path']}/{args['file_name']}"
        return args["file_name"]
    if action == "search_source_code":
        return args["source_code"]
    if action == "search_file_tree":
        return str(args.get("name"))
    return ""


class SearchManager:
    def __init__(self, graph: CodeGraph):
        self.kg = graph
        self.repo_path = graph.repo_path
        self.inv = graph.inverted_index
        self.history: Dict[Tuple[str, str], Frame] = {}
        self.history_query_set: set = set()

    # ------------------------------------------------------------ history
    def _record(self, action, search_input, query, content_unused, qtype, file_path, skeleton):
        key = (action, search_input)
        if key not in self.history:          # OrcaLoca reads the first matching row
            self.history[key] = Frame(action, search_input, query, qtype, file_path, skeleton)

    def frame(self, action: str, search_input: str) -> Optional[Frame]:
        return self.history.get((action, search_input))

    def check_and_add_query(self, query: Optional[str]) -> bool:
        """True if the query was already retrieved (duplicate). Otherwise registers it."""
        if query in self.history_query_set:
            return True
        if self.kg.exists(query):
            self.history_query_set.add(query)
        return False

    def distance(self, q1: Optional[str], q2: Optional[str]) -> int:
        if q1 is None or q2 is None:
            return -1
        return self.kg.hops(q1, q2)

    # ------------------------------------------------------------ helpers
    def _code(self, loc: Loc) -> str:
        return self.kg.code(loc)

    def _loc(self, uid: str) -> Optional[Loc]:
        return self.kg.loc(uid)

    def class_skeleton(self, class_uid: str) -> str:
        d = self.kg.node(class_uid)
        s = f"Class Signature: {d['signature']}\nDocstring: {d['docstring']}\n"
        for m in self.kg.children(class_uid):
            md = self.kg.node(m)
            s += f"\nMethod: {m.split('::')[-1]}\nMethod Signature: {md['signature']}\nDocstring: {md['docstring']}\n"
        return s

    def file_skeleton(self, file_uid: str) -> str:
        s = ""
        for c in self.kg.children(file_uid):
            d = self.kg.node(c)
            s += f"\n{d['type'].capitalize()}: {c.split('::')[-1]}\n"
            if d["type"] in ("function", "class"):
                if d["signature"]:
                    s += f"Signature: {d['signature']}\n"
                if d["docstring"]:
                    s += f"Docstring: {d['docstring']}\n"
        return s

    def _unique_def(self, name: str, types) -> Optional[str]:
        """UID of the (unique) definition of a name, by type."""
        for iv in self.kg.all_definitions(name):
            if iv.type not in types:
                continue
            if iv.type == "method":
                uid = f"{iv.file_path}::{iv.class_name}::{name}"
            elif iv.type == "file":
                uid = iv.file_path
            else:
                uid = f"{iv.file_path}::{name}"
            if self.kg.exists(uid):
                return uid
        return None

    # decomposition inputs -------------------------------------------------
    def class_methods(self, class_uid: str) -> Tuple[List[str], List[str]]:
        names, codes = [], []
        if not self.kg.exists(class_uid):
            return names, codes
        for m in self.kg.children(class_uid, ("method",)):
            names.append(m)
            codes.append(self._code(self._loc(m)))
        return names, codes

    def file_functions(self, file_uid: str) -> Tuple[List[str], List[str]]:
        """Functions, plus classes of at most 100 lines (OrcaLoca get_file_functions)."""
        names, codes = [], []
        if not self.kg.exists(file_uid):
            return names, codes
        for c in self.kg.children(file_uid, ("function", "class")):
            loc = self._loc(c)
            if self.kg.ntype(c) == "class" and loc.end_line - loc.start_line > CLASS_SKELETON_LINES:
                continue
            names.append(c)
            codes.append(self._code(loc))
        return names, codes

    def disambiguous_paths(self, name: str) -> List[str]:
        return [iv.file_path for iv in self.inv.get(name, [])]

    def disambiguous_methods(self, method_name, class_name=None, file_path=None):
        names, codes = [], []

        def add(iv):
            uid = (f"{iv.file_path}::{iv.class_name}::{method_name}" if iv.class_name
                   else f"{iv.file_path}::{method_name}")
            loc = self._loc(uid)
            if loc is not None:
                names.append(uid)
                codes.append(self._code(loc))

        if file_path is not None and class_name is not None:
            uid = f"{file_path}::{class_name}::{method_name}"
            loc = self._loc(uid)
            if loc is not None:
                names.append(uid)
                codes.append(self._code(loc))
            return names, codes
        for iv in self.inv.get(method_name, []):
            if file_path is not None and iv.file_path != file_path:
                continue
            if class_name is not None and iv.class_name != class_name:
                continue
            add(iv)
        return names, codes

    def _disamb(self, header: str, locs, with_class: bool) -> str:
        res = header
        for i, iv in enumerate(locs):
            res += f"Possible Location {i + 1}:\nFile Path: {iv.file_path}\n"
            if with_class and iv.class_name:
                res += f"Containing Class: {iv.class_name}\n"
            res += "\n"
        return res

    # ------------------------------------------------------------ tools
    def search_file_tree(self, name: str = None, max_depth: int = None) -> str:
        self._record("search_file_tree", str(name), name, "", "file_tree", "", False)
        return self.kg.file_tree(name, max_depth)

    def search_file_contents(self, file_name: str, directory_path: str = None) -> str:
        if directory_path is not None:
            node = os.path.normpath(f"{directory_path}/{file_name}")
            si = f"{directory_path}/{file_name}"
            if self.kg.ntype(node) != "file":
                return f"Cannot find the file {file_name} in {directory_path}"
            loc = self._loc(node)
        else:
            si = file_name
            if file_name in self.inv:
                locs = self.inv[file_name]
                res = self._disamb(f"Multiple matches found for file {file_name}. \n", locs, False)
                self._record("search_file_contents", si, file_name, res, "disambiguation", "", False)
                return f"<Disambiguation>\n{res}</Disambiguation>"
            node = self._unique_def(file_name, ("file",))
            if node is None:
                return f"Cannot find the file {file_name}"
            loc = self._loc(node)
        if loc.end_line - loc.start_line <= FILE_SKELETON_LINES:
            content = self._code(loc)
            self._record("search_file_contents", si, loc.node_name, content, "file", loc.file_name, False)
            return f"File Path: {loc.file_name} \nFile Content: \n{content}"
        snap = self.file_skeleton(loc.node_name)
        self._record("search_file_contents", si, loc.node_name, snap, "file", loc.file_name, True)
        return f"File Path: {loc.file_name} \nFile Skeleton: \n{snap}"

    def search_source_code(self, file_path: str, source_code: str) -> str:
        abs_path = os.path.join(self.repo_path, file_path)
        content = f"Cannot find the context of {source_code} in {file_path}"
        if os.path.isfile(abs_path):
            def norm(c):
                return re.sub(r"\s+", " ", c.strip())
            with open(abs_path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            lines = text.splitlines(keepends=True)
            target = norm(source_code)
            try:
                tree = ast.parse(text)
            except (SyntaxError, ValueError):
                tree = None
            if tree is not None:
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        body = "".join(lines[node.lineno - 1: node.end_lineno])
                        if target in norm(body):
                            content = body
                            break
        self._record("search_source_code", source_code, source_code, content, "source_code", file_path, False)
        return f"File Path: {file_path} \nCode Snippet: \n{content}"

    def _class_result(self, action, si, loc: Loc) -> str:
        if loc.end_line - loc.start_line <= CLASS_SKELETON_LINES:
            content = self._code(loc)
            self._record(action, si, loc.node_name, content, "class", loc.file_name, False)
            return f"File Path: {loc.file_name} \nClass Content: \n{content}"
        snap = self.class_skeleton(loc.node_name)
        self._record(action, si, loc.node_name, snap, "class", loc.file_name, True)
        return f"File Path: {loc.file_name} \nClass Skeleton: \n{snap}"

    def search_class(self, class_name: str, file_path: str = None) -> str:
        if file_path is not None:
            uid = f"{file_path}::{class_name}"
            if self.kg.ntype(uid) != "class":
                return f"Cannot find the class {class_name} in {file_path}"
            return self._class_result("search_class", uid, self._loc(uid))
        if class_name in self.inv:
            locs = self.inv[class_name]
            res = self._disamb(f"Multiple matched classes found about class: {class_name}. \n", locs, False)
            self._record("search_class", class_name, class_name, res, "disambiguation", "", False)
            return f"<Disambiguation>\n{res}</Disambiguation>"
        uid = self._unique_def(class_name, ("class",))
        if uid is None:
            return f"Cannot find the class {class_name}"
        return self._class_result("search_class", class_name, self._loc(uid))

    def search_method_in_class(self, class_name: str, method_name: str, file_path: str = None) -> str:
        def ok(uid, si, action="search_method_in_class"):
            loc = self._loc(uid)
            content = self._code(loc)
            self._record(action, si, loc.node_name, content, "method", loc.file_name, False)
            return f"File Path: {loc.file_name} \nMethod Content: \n{content}"

        if file_path is not None:
            uid = f"{file_path}::{class_name}::{method_name}"
            if self.kg.ntype(uid) != "method":
                return f"Cannot find the method {method_name} in {class_name} in {file_path}"
            return ok(uid, uid)
        si = f"{class_name}::{method_name}"
        same_class = [iv for iv in self.inv.get(method_name, []) if iv.class_name == class_name]
        if len(same_class) > 1:
            res = self._disamb(f"Multiple matched methods found about method: {method_name} in class: "
                               f"{class_name}. \n", same_class, True)
            self._record("search_method_in_class", si, method_name, res, "disambiguation", "", False)
            return f"<Disambiguation>\n{res}</Disambiguation>"
        if class_name in self.inv:          # class name not unique: find the file holding the method
            for iv in self.inv[class_name]:
                uid = f"{iv.file_path}::{class_name}::{method_name}"
                if self.kg.ntype(uid) == "method":
                    return ok(uid, si)
            return f"Cannot find the method {method_name} in {class_name}"
        for iv in self.kg.all_definitions(method_name):
            if iv.type == "method" and iv.class_name == class_name:
                uid = f"{iv.file_path}::{class_name}::{method_name}"
                if self.kg.exists(uid):
                    return ok(uid, si)
        return f"Cannot find the method {method_name} in {class_name}"

    def search_callable(self, query_name: str, file_path: str = None) -> str:
        if file_path is not None:
            si = f"{file_path}::{query_name}"
            in_file = [iv for iv in self.inv.get(query_name, []) if iv.file_path == file_path]
            if len(in_file) > 1:
                res = f"Multiple matched callables found about query {query_name} in {file_path}. \n"
                for i, iv in enumerate(in_file):
                    res += f"Possible Location {i + 1}:\nFile Path: {iv.file_path}\n"
                    if iv.class_name:
                        res += f"Containing Class: {iv.class_name}\n"
                    res += "\n"
                self._record("search_callable", si, query_name, res, "disambiguation", file_path, False)
                return f"<Disambiguation>\n{res}</Disambiguation>"
            uid = self._query_in_file(file_path, query_name)
            if uid is None:
                return f"Cannot find the definition of {query_name} in {file_path}"
            return self._callable_result(si, uid, query_name, file_path)
        si = query_name
        if query_name in self.inv:
            locs = self.inv[query_name]
            res = self._disamb(f"Multiple matched callables found about query {query_name}. \n", locs, True)
            self._record("search_callable", si, query_name, res, "disambiguation", "", False)
            return f"<Disambiguation>\n{res}</Disambiguation>"
        uid = self._unique_def(query_name, ("class", "function", "method", "global_variable"))
        if uid is None:
            return f"Cannot find the definition of {query_name}"
        return self._callable_result(si, uid, query_name, None)

    def _query_in_file(self, file_path, name) -> Optional[str]:
        """Top-level entity of that name in the file, else a method of a class in it."""
        file_uid = os.path.normpath(file_path)
        if self.kg.ntype(file_uid) != "file":
            return None
        for c in self.kg.children(file_uid):
            if c.split("::")[-1] == name:
                return c
        for c in self.kg.children(file_uid, ("class",)):
            for m in self.kg.children(c):
                if m.split("::")[-1] == name:
                    return m
        return None

    def _callable_result(self, si, uid, query_name, file_path) -> str:
        loc = self._loc(uid)
        ntype = self.kg.ntype(uid)
        if ntype == "class":
            content = self.search_class(query_name, file_path)
            self._record("search_callable", si, loc.node_name, content, "class", loc.file_name,
                         (loc.end_line - loc.start_line) > CLASS_SKELETON_LINES)
            return content
        content = self._code(loc)
        self._record("search_callable", si, loc.node_name, content, ntype, loc.file_name, False)
        return f"File Path: {loc.file_name} \nQuery Type: {ntype} \nCode Snippet: \n{content}"

    # ------------------------------------------------------------ dispatch
    def call(self, action: str, args: dict) -> str:
        fn = getattr(self, action, None)
        if action not in TOOL_NAMES or fn is None:
            return f"Error: Tool {action} not found."
        try:
            return fn(**args)
        except TypeError as e:
            return f"Error: {e!s}"
