"""Execution tracer for the Stage 2 code analysis agent. Runs INSIDE the sandbox, under the SWE-bench
environment's own Python (3.6+). Standard library only; no f-string debugging syntax, no dataclasses,
no walrus, so it runs on old Django environments.

Runs a script or a module (e.g. pytest) under sys.settrace and records repository code only.

Modes
  function   call / return / exception events of repository functions (caller, depth, arguments,
             return values). Gives the dynamic call graph.
  line       executed lines inside the target functions / files (order kept; repeats counted).
  variable   like line, plus the values of the watched local variables whenever they change.
             line and variable mode need --functions or --files (otherwise they would be far too large).

State before / after and in between (2026-12-12)
  after       (all modes, on by default; --no-after turns it off) at every return, arguments that are objects or
              containers are recorded again from the SAME objects that were passed in, and the return event
              carries "args_changed": {name: value now} for those whose recorded value differs from the value at
              the call. Shows in-place changes (a field set on self, an item appended to a list argument).
              Rebinding the parameter name inside the function is not a change the caller can see and is not
              reported. With the default safe values an object shows only its type, so changes INSIDE it are only
              visible with --snapshot. variable mode: the return event also carries "changed" (watched
              variables after the last line ran).
  --state-functions name,Class.name   function mode: for these functions also write line events with the
              local variables that changed ("changed", values BEFORE that line runs; all locals, or only --watch
              names if given), i.e. the state between call and return. The return event carries the final values.
  --dataflow  on line events (line / variable mode, or --state-functions): every event gets an "id"; a line
              event carries "uses": {local: id of the event where it got its value} for the local variables the
              line reads, and "assigned": {local: id} for locals that got a new value (new binding, or a recorded
              value that changed) on the previous line of the same call, whose event id is given. A parameter's
              value comes from the call event. Only local variables of the traced function; globals, attributes
              (self.x) and closure variables are not linked. Which names a line reads is worked out from its
              source text (tokens), so it is approximate for unusual lines; generator frames restart their links
              at each resume.

Values are shown SAFELY by default: numbers, strings, bytes, None, bools and small containers of
those are shown in full (shortened); any other object is shown as <ClassName at 0x..> WITHOUT calling
its repr, because repr can run code (Django QuerySets query the database, lazy objects get
evaluated) and so change what the program does. --full-repr calls repr() anyway.

  python tracer.py --mode function --out /tmp/trace/T1.jsonl [--root /testbed] [--files a.py,b.py]
                   [--functions name,Class.name] [--watch x,y] [--max-events 20000] [--timeout 120]
                   [--no-args] [--no-returns] [--full-repr] [--repr-len 200] [--no-after]
                   [--state-functions name,Class.name] [--dataflow]
                   (--script path/to/script.py [args ...] | --module pytest [args ...])
Prints one JSON summary to stdout (last line, prefixed TRACE_SUMMARY:) and writes all events to --out.

Function names are file::Class.method with Class = the class that DEFINES the method (not the class of
the object it runs on); bare names where that cannot be found. In function mode, calls made while a
repository module or class body is executing (i.e. during imports) are counted separately and are not
written as events unless --import-events is given.
"""

import argparse
import io
import json
import keyword
import linecache
import os
import runpy
import signal
import sys
import threading
import time
import tokenize
import traceback
import types
import weakref

SAFE_SCALARS = (int, float, complex, bool, type(None), str, bytes)


def _isa(v, classes):
    """isinstance by the object's real type only. Plain isinstance() falls back to reading v.__class__, and
    some objects make __class__ a property that runs code: Django's LazyObject / SimpleLazyObject /
    LazySettings load (evaluate) themselves when it is read."""
    return issubclass(type(v), classes)
CO_OPTIMIZED = 0x0001          # set for function code; not set for module and class bodies


def line_names(src):
    """Names a source line READS (approximate, from tokens): NAME tokens that are not keywords, not attributes
    (after "."), not keyword arguments (name= inside brackets), not assignment targets (before a top-level "="),
    not bound by for ... in / as / import / def / class."""
    out, toks = [], []
    try:
        for t in tokenize.generate_tokens(io.StringIO(src.strip() + "\n").readline):
            toks.append(t)
    except Exception:                       # unterminated bracket of a multi-line statement: keep what was read
        pass
    toks = [(t[0], t[1]) for t in toks if t[0] in (tokenize.NAME, tokenize.OP)]
    eq = None                               # index of the top-level "=" (assignment)
    depth = 0
    for i, (k, v) in enumerate(toks):
        if v in "([{" and k == tokenize.OP:
            depth += 1
        elif v in ")]}" and k == tokenize.OP:
            depth -= 1
        elif v == "=" and depth == 0 and eq is None:
            eq = i
    depth, binding = 0, None
    for i, (k, v) in enumerate(toks):
        if k == tokenize.OP:
            if v in "([{":
                depth += 1
            elif v in ")]}":
                depth -= 1
            continue
        if keyword.iskeyword(v):
            binding = {"for": "for", "as": "as", "import": "import", "def": "def", "class": "def",
                       "in": None}.get(v, binding if binding == "import" else None)
            continue
        prev = toks[i - 1][1] if i else ""
        nxt = toks[i + 1][1] if i + 1 < len(toks) else ""
        if prev == "." or (nxt == "=" and depth > 0):
            continue
        if binding in ("for", "import"):
            continue
        if binding in ("as", "def"):
            binding = None
            continue
        if eq is not None and i < eq and depth == 0 and nxt in ("=", ",", ":"):
            continue
        if v not in out:
            out.append(v)
    return out


class _Timeout(BaseException):
    pass


def _base_repr(v):
    """repr of a scalar through its BUILT-IN class's repr, so a subclass's own __repr__ never runs."""
    for base in (bool, int, float, complex, str, bytes):
        if _isa(v, base):
            r = base.__repr__(v)
            return r if type(v) is base else "%s(%s)" % (type(v).__name__, r)
    return "None"


def _seq_items(v):
    """Items of a list / tuple / set / frozenset (or subclass) via the built-in class's own methods."""
    for base in (list, tuple, set, frozenset):
        if _isa(v, base):
            return list(base.__iter__(v)), base.__len__(v)
    return [], 0


def safe_repr(v, limit, full, depth=0):
    # 2026-12-11: subclasses' own methods (__repr__, __iter__, __len__, items) are never called; containers
    # and scalars are read through the built-in base class (trap-object tests in tests/test_snapshot.py)
    try:
        if full:
            r = repr(v)
        elif _isa(v, SAFE_SCALARS):
            r = _base_repr(v)
        elif _isa(v, (list, tuple, set, frozenset)) and depth < 2:
            allitems, n = _seq_items(v)
            items = allitems[:8]
            inner = ", ".join(safe_repr(x, limit, full, depth + 1) for x in items)
            more = ", ..." if n > 8 else ""
            if _isa(v, list):
                r = "[" + inner + more + "]"
            elif _isa(v, tuple):
                r = "(" + inner + ("," if len(items) == 1 else "") + more + ")"
            else:
                r = type(v).__name__ + "({" + inner + more + "})"
        elif _isa(v, dict) and depth < 2:
            items = list(dict.items(v))[:8]
            inner = ", ".join(safe_repr(k, limit, full, depth + 1) + ": " + safe_repr(x, limit, full, depth + 1)
                              for k, x in items)
            r = "{" + inner + (", ..." if dict.__len__(v) > 8 else "") + "}"
        else:
            r = "<%s at 0x%x>" % (type(v).__name__, id(v))
    except BaseException as e:      # repr itself failed
        r = "<repr failed: %s>" % type(e).__name__
    if len(r) > limit:
        r = r[:limit] + "...[%d chars]" % len(r)
    return r


# ---------------------------------------------------------------- snapshots (--snapshot)
# Record what an object STORES (its instance dict or slots), using only Python's built-in access paths, so
# that no code of the object's class runs: no getattr / repr / str / __eq__ / __len__ / __iter__ / properties
# / pickling. Lazy objects stay unevaluated (a Django QuerySet keeps _result_cache None, an unconfigured
# LazySettings keeps _wrapped = the "empty" marker). Every event records the object's CURRENT fields again
# (state changes over time); the "@id" label stays the same for the same object across the trace. Output:
#   {"@type": "Columns", "@id": "Columns#3", "table": {...}, "columns": ["name"]}   an object
#   {"@ref": "Columns#3"}                    the same object again inside the same recorded value
#   {"@type": ..., "@id": ...}               an object beyond the depth limit
#   "@unset" (slot without value); {"@more": N} (N more items / fields not shown)
#   {"@function": "mod.qualname"}, {"@class": "qualname"}, {"@module": "name"}
#   numpy arrays: {"@type": "ndarray", "shape": [...], "dtype": "...", "values": [...] (small arrays only)}
_MISSING = object()
_UNSET = "@unset"
_TYPE_DICT = type.__dict__["__dict__"]          # type -> its own mappingproxy (C)
_TYPE_MRO = type.__dict__["__mro__"]
_TYPE_NAME = type.__dict__["__name__"]
_TYPE_QUALNAME = type.__dict__["__qualname__"]
_TYPE_MODULE = type.__dict__["__module__"]      # also works for C types (e.g. numpy.ndarray), whose module
                                                # is not stored in their own __dict__
_MEMBER = types.MemberDescriptorType            # __slots__ entries
_GETSET = types.GetSetDescriptorType            # C-level attributes (e.g. the standard __dict__)
_SCALARS = (bool, int, float, complex, type(None))


def _class_attr(tp, name):
    for k in _TYPE_MRO.__get__(tp):
        d = _TYPE_DICT.__get__(k)
        if name in d:
            return d[name]
    return _MISSING


def _type_name(tp):
    try:
        return _TYPE_QUALNAME.__get__(tp)
    except Exception:
        return _TYPE_NAME.__get__(tp)


def _fields(obj, tp):
    """(name, value) pairs from slots and the instance dict, without running the class's code."""
    out = []
    seen = set()
    for k in _TYPE_MRO.__get__(tp):
        d = _TYPE_DICT.__get__(k)
        slots = d.get("__slots__", ())
        if _isa(slots, str):
            slots = (slots,)
        try:
            slots = tuple(slots)
        except Exception:
            slots = ()
        for nm in slots:
            if type(nm) is not str or nm in ("__dict__", "__weakref__"):
                continue
            key = nm
            if nm.startswith("__") and not nm.endswith("__"):
                key = "_%s%s" % (_TYPE_NAME.__get__(k).lstrip("_"), nm)
            desc = d.get(key)
            if type(desc) is _MEMBER and key not in seen:
                seen.add(key)
                try:
                    out.append((nm, desc.__get__(obj, tp)))
                except AttributeError:
                    out.append((nm, _UNSET))
    desc = _class_attr(tp, "__dict__")
    if type(desc) is _GETSET:                       # the standard C-level __dict__, never a Python property
        try:
            inst = desc.__get__(obj, tp)
        except Exception:
            inst = None
        if type(inst) is dict:
            for nm, v in dict.items(inst):
                if type(nm) is str and nm not in seen:
                    out.append((nm, v))
    return out


class Snapshotter(object):
    def __init__(self, depth=3, items=20, str_len=200):
        self.depth, self.items, self.str_len = depth, items, str_len
        self.labels = {}            # id -> (weakref, label): identity across events, without keeping objects alive
        self.counts = {}

    def _label(self, obj, tname):
        """Same object -> same label for the whole trace (while it is alive), without keeping it alive."""
        i = id(obj)
        hit = self.labels.get(i)
        if hit is not None and hit[0]() is obj:
            return hit[1]
        n = self.counts.get(tname, 0) + 1
        self.counts[tname] = n
        lab = "%s#%d" % (tname, n)
        try:
            self.labels[i] = (weakref.ref(obj), lab)
        except TypeError:          # not weak-referenceable: the label holds only within this value
            pass
        return lab

    def _str(self, s):
        return s if len(s) <= self.str_len else s[:self.str_len] + "...[%d chars]" % len(s)

    def take(self, v, depth=None, local=None):
        depth = self.depth if depth is None else depth
        local = set() if local is None else local
        tp = type(v)
        if tp in _SCALARS:
            return v if tp is not complex else [v.real, v.imag]
        if tp is str:
            return self._str(v)
        if tp is bytes:
            return self._str(bytes.__repr__(v))
        if _isa(v, str):                      # str subclass: its stored text, via str's own C method
            return {"@type": _type_name(tp), "value": self._str(str.__str__(v))}
        if _isa(v, int) and not _isa(v, bool):
            return {"@type": _type_name(tp), "value": int.__index__(v)}
        if _isa(v, float):
            return {"@type": _type_name(tp), "value": float.__float__(v)}
        if tp in (types.FunctionType, types.BuiltinFunctionType, types.BuiltinMethodType):
            return {"@function": "%s.%s" % (v.__module__, v.__qualname__)}
        if tp is types.MethodType:
            f = v.__func__
            if type(f) is types.FunctionType:
                return {"@function": "%s.%s" % (f.__module__, f.__qualname__), "bound": True}
            return {"@function": "?", "bound": True, "@callable_type": _type_name(type(f))}
        if _isa(v, type):
            return {"@class": _type_name(v)}
        if _isa(v, types.ModuleType):
            d = _class_attr(tp, "__dict__")
            nm = "?"
            if type(d) is _GETSET:
                md = d.__get__(v, tp)
                if type(md) is dict:
                    nm = dict.get(md, "__name__", "?")
            return {"@module": nm}
        i = id(v)
        if i in local and _isa(v, (list, tuple, dict, set, frozenset)):
            return {"@ref": "(cycle)"}
        if _isa(v, (list, tuple)):
            if depth <= 0:
                return {"@type": _type_name(tp), "@len": (list.__len__(v) if _isa(v, list) else tuple.__len__(v))}
            local.add(i)
            it = list.__iter__(v) if _isa(v, list) else tuple.__iter__(v)
            out = []
            for k, x in enumerate(it):
                if k >= self.items:
                    out.append({"@more": (list.__len__(v) if _isa(v, list) else tuple.__len__(v)) - k})
                    break
                out.append(self.take(x, depth - 1, local))
            local.discard(i)
            return out
        if _isa(v, dict):
            if depth <= 0:
                return {"@type": _type_name(tp), "@len": dict.__len__(v)}
            local.add(i)
            out = {}
            for k, (kk, x) in enumerate(dict.items(v)):
                if k >= self.items:
                    out["@more"] = dict.__len__(v) - k
                    break
                out[self._key(kk)] = self.take(x, depth - 1, local)
            local.discard(i)
            return out
        if _isa(v, (set, frozenset)):
            base = set if _isa(v, set) else frozenset
            if depth <= 0:
                return {"@type": _type_name(tp), "@len": base.__len__(v)}
            local.add(i)
            vals = [self.take(x, depth - 1, local) for x in list(base.__iter__(v))[:self.items]]
            local.discard(i)
            vals.sort(key=lambda x: json.dumps(x, sort_keys=True, default=str))
            return {"@set": vals}
        tname = _type_name(tp)
        try:
            mod = _TYPE_MODULE.__get__(tp)
        except Exception:
            mod = None
        if type(mod) is str and mod.split(".")[0] == "numpy":
            return self._numpy(v, tp, tname)
        lab = self._label(v, tname)
        if i in local:                               # already shown inside this same value (repeat or cycle)
            return {"@ref": lab}
        out = {"@type": tname, "@id": lab}
        if depth <= 0:
            return out
        local.add(i)
        if _isa(v, BaseException):
            out["args"] = self.take(BaseException.__dict__["args"].__get__(v, tp), depth - 1, local)
        fields = _fields(v, tp)
        for k, (nm, x) in enumerate(fields):
            if k >= self.items:
                out["@more"] = len(fields) - k
                break
            out[nm] = _UNSET if x is _UNSET else self.take(x, depth - 1, local)
        return out

    def _key(self, k):
        if type(k) is str:
            return k
        if type(k) in _SCALARS:
            return json.dumps(k)
        return "@" + _type_name(type(k))

    def _numpy(self, v, tp, tname):
        out = {"@type": tname}
        try:
            for nm in ("shape", "size"):
                d = _class_attr(tp, nm)
                if type(d) is _GETSET:
                    x = d.__get__(v, tp)
                    out[nm] = list(tuple.__iter__(x)) if type(x) is tuple else (x if type(x) is int else None)
            d = _class_attr(tp, "dtype")
            if type(d) is _GETSET:
                out["dtype"] = str(d.__get__(v, tp))           # numpy's C-level dtype name
            size = out.get("size")
            tl = _class_attr(tp, "tolist")
            if (size is None or (type(size) is int and size <= self.items)) and \
                    type(tl) is types.MethodDescriptorType:
                out["values"] = self.take(tl(v), 2)
        except Exception as e:
            out["@error"] = type(e).__name__
        return out


class Tracer(object):
    def __init__(self, args):
        self.a = args
        self.root = os.path.realpath(args.root)
        self.files = [f.strip() for f in (args.files or "").split(",") if f.strip()]
        self.functions = [f.strip() for f in (args.functions or "").split(",") if f.strip()]
        self.watch = [w.strip() for w in (args.watch or "").split(",") if w.strip()]
        self.snap = Snapshotter(args.snapshot_depth, args.snapshot_items, args.repr_len) if args.snapshot else None
        self.snap_functions = [f.strip() for f in (args.snapshot_functions or "").split(",") if f.strip()]
        self.out = open(args.out, "w")
        self.n = 0
        self.truncated = False
        self.stopped = False
        self.started = time.time()
        self.depth = {}             # thread id -> current depth of recorded repo frames
        # NOTE: code objects compare equal across files when their contents match (e.g. two empty
        # __init__.py files), so every cache keyed on a code object also includes its filename.
        self.code_cache = {}        # (code, filename) -> (relpath or None, in_target)
        self.qual_cache = {}        # (code, filename) -> qualified name
        self.calls = {}             # "file::qualname" -> count (outside imports)
        self.call_order = []        # first-seen order
        self.import_calls = {}      # same, for calls made during imports (module / class bodies running)
        self.import_order = []
        self.import_depth = {}      # thread id -> repo module/class bodies currently executing
        self.lines = {}             # "file::qualname" -> {line: count}
        self.last_vals = {}         # frame id -> {name: repr}
        self.exceptions = []
        self.state_functions = [f.strip() for f in (getattr(args, "state_functions", "") or "").split(",")
                                if f.strip()]
        self.after = not getattr(args, "no_after", False)
        self.dataflow = bool(getattr(args, "dataflow", False))
        self.fstate = {}            # frame id -> {"prev": event id, "ids": {name: id}, "defs": {name: event id}}
        self.names_cache = {}       # (filename, line) -> names the line reads

    # --- helpers
    def value(self, v, key):
        """How a recorded value is written: a snapshot (--snapshot, for the chosen functions) or safe_repr."""
        if self.snap is not None and self.snap_on(key):
            try:
                return self.snap.take(v)
            except Exception as e:                    # never let recording break the traced program
                return {"@snapshot_error": type(e).__name__}
        return safe_repr(v, self.a.repr_len, self.a.full_repr)

    def snap_on(self, key):
        if not self.snap_functions:
            return True
        name = key.split("::")[-1]
        short = name.split(".")[-1]
        return any(name == f or name.endswith("." + f) or short == f for f in self.snap_functions)

    def state_on(self, key):
        if not self.state_functions:
            return False
        name = key.split("::")[-1]
        short = name.split(".")[-1]
        return any(name == f or name.endswith("." + f) or short == f for f in self.state_functions)

    def recorded(self, v, key):
        """A recorded value in comparable form (snapshots as sorted JSON text)."""
        r = self.value(v, key)
        return r, (r if isinstance(r, str) else json.dumps(r, sort_keys=True))

    def before_args(self, frame, key, names):
        """Objects / containers passed in, kept (strong reference until return) with their recorded value."""
        if not self.after:
            return None
        out = {}
        for n in names:
            if n in frame.f_locals:
                v = frame.f_locals[n]
                if not _isa(v, SAFE_SCALARS):
                    out[n] = (v, self.recorded(v, key)[1])
        return out or None

    def args_changed(self, before, key):
        ch = {}
        for n, (v, old) in before.items():
            r, txt = self.recorded(v, key)
            if txt != old:
                ch[n] = r
        return ch

    def start_frame(self, frame, call_id):
        loc = frame.f_locals
        self.fstate[id(frame)] = {"prev": call_id, "ids": dict((n, id(v)) for n, v in loc.items()),
                                  "defs": dict((n, call_id) for n in loc), "vals": {}}

    def uses(self, frame):
        ck = (frame.f_code.co_filename, frame.f_lineno)
        u = self.names_cache.get(ck)
        if u is None:
            u = line_names(linecache.getline(frame.f_code.co_filename, frame.f_lineno))
            self.names_cache[ck] = u
        return u

    def state_line(self, frame, key, ev, names, final=False):
        """Fill a line (or, final=True, a return) event with changed locals and data-flow links.
        names: list of watched names, "ALL" for every local, or None (no values)."""
        st = self.fstate.get(id(frame))
        loc = frame.f_locals
        changed, valchg = {}, set()
        if names is not None and st is not None:
            vals = st["vals"]
            for w in (list(loc) if names == "ALL" else names):
                if w in loc:
                    r, txt = self.recorded(loc[w], key)
                    if vals.get(w) != txt:
                        if w in vals:
                            valchg.add(w)
                        changed[w] = r
                        vals[w] = txt
            if changed:
                ev["changed"] = changed           # line: values BEFORE this line runs; return: final values
        if self.dataflow and st is not None:
            prev, ids = st["prev"], st["ids"]
            assigned = {}
            for n, v in loc.items():
                if ids.get(n) != id(v) or n in valchg:
                    assigned[n] = prev
                    st["defs"][n] = prev
                    ids[n] = id(v)
            for n in [n for n in ids if n not in loc]:   # deleted
                ids.pop(n, None)
                st["defs"].pop(n, None)
            if assigned:
                ev["assigned"] = assigned
            if not final:
                u = dict((n, st["defs"].get(n)) for n in self.uses(frame) if n in loc)
                if u:
                    ev["uses"] = u

    def rel(self, filename):
        if not filename or filename.startswith("<"):      # <frozen ...>, <string>, <stdin>
            return None
        try:
            p = os.path.realpath(filename)
        except Exception:
            return None
        if not p.startswith(self.root + os.sep):
            return None
        r = os.path.relpath(p, self.root)
        if "site-packages" in r or r.startswith(".git"):
            return None
        return r

    def qualname(self, frame):
        code = frame.f_code
        ck = (code, code.co_filename)
        q = self.qual_cache.get(ck)
        if q is None:
            q = self._qualname(frame)
            self.qual_cache[ck] = q
        return q

    def _qualname(self, frame):
        code = frame.f_code
        name = code.co_name
        cq = getattr(code, "co_qualname", None)          # Python 3.11+: exact
        if cq:
            return cq.replace(".<locals>", "")
        if not code.co_flags & CO_OPTIMIZED:             # module or class body
            return name
        loc = frame.f_locals
        try:
            if "self" in loc:
                start = type(loc["self"])
            elif "cls" in loc and _isa(loc["cls"], type):
                start = loc["cls"]
            else:
                return name
            k = defining_class(start, code)
            if k is not None:
                return k.__name__ + "." + name
        except Exception:
            pass
        return name                                      # defining class not found: bare name

    def info(self, frame):
        code = frame.f_code
        ck = (code, code.co_filename)
        if ck in self.code_cache:
            return self.code_cache[ck]
        rel = self.rel(code.co_filename)
        tgt = False
        if rel is not None:
            if self.files and any(rel == f or rel.endswith("/" + f) or rel.endswith(f) for f in self.files):
                tgt = True
            if self.functions:
                q = self.qualname(frame)
                if code.co_name in self.functions or q in self.functions or any(
                        q.endswith("." + f) or f == code.co_name for f in self.functions):
                    tgt = True
            if not self.files and not self.functions:
                tgt = self.a.mode == "function"
        res = (rel, tgt)
        self.code_cache[ck] = res
        return res

    def emit(self, ev):
        if self.stopped:
            return None
        if self.n >= self.a.max_events:
            self.truncated = True
            self.stopped = True
            return None
        self.n += 1
        if self.dataflow:
            ev["id"] = self.n
        ev["t"] = round(time.time() - self.started, 4)
        self.out.write(json.dumps(ev) + "\n")
        return self.n

    def caller_of(self, frame):
        f = frame.f_back
        while f is not None:
            r = self.rel(f.f_code.co_filename)
            if r is not None:
                return "%s::%s:%d" % (r, self.qualname(f), f.f_lineno)
            f = f.f_back
        return None

    # --- trace functions
    def global_trace(self, frame, event, arg):
        if self.stopped or event != "call":
            return None
        rel, tgt = self.info(frame)
        if rel is None:
            return None
        key = "%s::%s" % (rel, self.qualname(frame))
        tid = threading.current_thread().ident
        if self.a.mode == "function":
            # repo module or class body being imported; the program's own __main__ body is not an import
            body = (not frame.f_code.co_flags & CO_OPTIMIZED) and frame.f_globals.get("__name__") != "__main__"
            importing = self.import_depth.get(tid, 0) > 0 or body
            if importing:
                counts, order = self.import_calls, self.import_order
            else:
                counts, order = self.calls, self.call_order
            if tgt:
                counts[key] = counts.get(key, 0) + 1
                if counts[key] == 1:
                    order.append(key)
            if body:
                self.import_depth[tid] = self.import_depth.get(tid, 0) + 1
            emit = tgt and (not importing or self.a.import_events)
            if not emit:
                return self.local_body(tid, key, tgt, importing) if body else None
            d = self.depth.get(tid, 0)
            ev = {"ev": "call", "fn": key, "line": frame.f_lineno, "depth": d, "caller": self.caller_of(frame)}
            if importing:
                ev["phase"] = "import"
            co = frame.f_code
            names = arg_names(co)
            if not self.a.no_args:
                ev["args"] = dict((n, self.value(frame.f_locals.get(n), key))
                                  for n in names if n in frame.f_locals)
            before = self.before_args(frame, key, names) if not body else None
            call_id = self.emit(ev)
            self.depth[tid] = d + 1
            state = (not body) and self.state_on(key)
            if state:
                self.start_frame(frame, call_id)
            return self.local_function(key, tid, body, before, state)
        # line / variable modes
        if not tgt:
            return None
        self.calls[key] = self.calls.get(key, 0) + 1
        if self.calls[key] == 1:
            self.call_order.append(key)
        before = self.before_args(frame, key, arg_names(frame.f_code)) if frame.f_code.co_flags & CO_OPTIMIZED else None
        call_id = self.emit({"ev": "call", "fn": key, "line": frame.f_lineno, "caller": self.caller_of(frame)})
        self.start_frame(frame, call_id)
        return self.local_lines(key, before)

    def local_body(self, tid, key, tgt, importing):
        # module / class body that is not written as events: only keep the import depth right
        def trace(frame, event, arg):
            if event == "return":
                self.import_depth[tid] = max(0, self.import_depth.get(tid, 1) - 1)
            return trace
        return trace

    def local_function(self, key, tid, body=False, before=None, state=False):
        names = ("ALL" if not self.watch else self.watch) if state else None

        def trace(frame, event, arg):
            if event == "line":
                if state:
                    d = self.lines.setdefault(key, {})
                    d[frame.f_lineno] = d.get(frame.f_lineno, 0) + 1
                    ev = {"ev": "line", "fn": key, "line": frame.f_lineno}
                    self.state_line(frame, key, ev, names)
                    i = self.emit(ev)
                    st = self.fstate.get(id(frame))
                    if st is not None and i is not None:
                        st["prev"] = i
            elif event == "return":
                if body:
                    self.import_depth[tid] = max(0, self.import_depth.get(tid, 1) - 1)
                self.depth[tid] = max(0, self.depth.get(tid, 1) - 1)
                ev = {"ev": "return", "fn": key, "line": frame.f_lineno}
                if not self.a.no_returns:
                    ev["value"] = self.value(arg, key)
                if before:
                    ch = self.args_changed(before, key)
                    if ch:
                        ev["args_changed"] = ch
                if state:
                    self.state_line(frame, key, ev, names, final=True)
                    self.fstate.pop(id(frame), None)
                self.emit(ev)
            elif event == "exception":
                self.emit_exception(frame, key, arg)
            return trace
        return trace

    def emit_exception(self, frame, key, arg):
        exc_type, exc, _ = arg
        self.emit({"ev": "exception", "fn": key, "line": frame.f_lineno,
                   "type": getattr(exc_type, "__name__", str(exc_type)),
                   "message": safe_repr(str(exc), self.a.repr_len, True),
                   "note": "raised or passing through; may be caught"})

    def local_lines(self, key, before=None):
        names = (self.watch or None) if self.a.mode == "variable" else None

        def trace(frame, event, arg):
            if event == "line":
                d = self.lines.setdefault(key, {})
                d[frame.f_lineno] = d.get(frame.f_lineno, 0) + 1
                ev = {"ev": "line", "fn": key, "line": frame.f_lineno}
                self.state_line(frame, key, ev, names)
                i = self.emit(ev)
                st = self.fstate.get(id(frame))
                if st is not None and i is not None:
                    st["prev"] = i
            elif event == "return":
                ev = {"ev": "return", "fn": key, "line": frame.f_lineno}
                if not self.a.no_returns:
                    ev["value"] = self.value(arg, key)
                if before:
                    ch = self.args_changed(before, key)
                    if ch:
                        ev["args_changed"] = ch
                self.state_line(frame, key, ev, names, final=True)
                self.fstate.pop(id(frame), None)
                self.emit(ev)
            elif event == "exception":
                self.emit_exception(frame, key, arg)
            return trace
        return trace


def arg_names(co):
    n = co.co_argcount + getattr(co, "co_kwonlyargcount", 0)
    names = list(co.co_varnames[:n])
    if co.co_flags & 0x04:                  # *args
        names.append(co.co_varnames[n])
        n += 1
    if co.co_flags & 0x08:                  # **kwargs
        names.append(co.co_varnames[n])
    return names


def _unwrap(v):
    # the function object behind a class attribute, without calling getattr on arbitrary objects
    if _isa(v, (staticmethod, classmethod)):
        return [v.__func__]
    if _isa(v, property):
        return [f for f in (v.fget, v.fset, v.fdel) if f is not None]
    if _isa(v, type(_unwrap)):
        out = [v]
        w = v.__dict__.get("__wrapped__")              # functools.wraps
        if w is not None:
            out.append(w)
        return out
    try:                                               # e.g. cached_property: a function in its own __dict__
        d = object.__getattribute__(v, "__dict__")
        return [x for x in d.values() if _isa(x, type(_unwrap))]
    except Exception:
        return []


def defining_class(start, code):
    # the class in start's MRO whose own attributes hold the function with this code object
    names = [code.co_name]
    if code.co_name.startswith("__") and not code.co_name.endswith("__"):
        names = []                                     # private name: stored mangled
    for k in type.mro(start) if isinstance(start, type) else []:
        d = k.__dict__
        cand = names or ["_%s%s" % (k.__name__.lstrip("_"), code.co_name)]
        for n in cand:
            v = d.get(n)
            if v is None:
                continue
            for f in _unwrap(v):
                fc = f.__code__
                if fc is code:
                    return k
    return None


def repo_frames(tb_list, tracer):
    out = []
    for fs in tb_list:
        r = tracer.rel(fs[0])
        if r is not None:
            out.append("%s:%d in %s" % (r, fs[1], fs[2]))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["function", "line", "variable"], default="function")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default="/testbed")
    p.add_argument("--files", default="")
    p.add_argument("--functions", default="")
    p.add_argument("--watch", default="")
    p.add_argument("--max-events", type=int, default=20000)
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--repr-len", type=int, default=200)
    p.add_argument("--no-args", action="store_true")
    p.add_argument("--no-returns", action="store_true")
    p.add_argument("--full-repr", action="store_true")
    p.add_argument("--snapshot", action="store_true",
                   help="record objects by their stored fields (instance dict / slots), without running their code")
    p.add_argument("--snapshot-functions", default="",
                   help="comma list: snapshot only in these functions (names like 'f' or 'Class.f'); default all")
    p.add_argument("--snapshot-depth", type=int, default=3)
    p.add_argument("--snapshot-items", type=int, default=20, help="max fields / items per object or container")
    p.add_argument("--no-after", action="store_true",
                   help="do not record object / container arguments again at return (args_changed)")
    p.add_argument("--state-functions", default="",
                   help="function mode: also write line events with changed locals for these functions")
    p.add_argument("--dataflow", action="store_true",
                   help="line events: event ids, which event set each local a line uses ('uses'/'assigned')")
    p.add_argument("--import-events", action="store_true",
                   help="function mode: also write call events made during imports")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--script")
    g.add_argument("--module")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if a.mode in ("line", "variable") and not (a.files or a.functions):
        print("TRACE_SUMMARY:" + json.dumps({"error": "line/variable mode needs --files or --functions"}))
        return 2
    if a.dataflow and a.mode == "function" and not a.state_functions:
        print("TRACE_SUMMARY:" + json.dumps({"error": "--dataflow needs line events: line/variable mode, "
                                                      "or --state-functions in function mode"}))
        return 2
    d = os.path.dirname(a.out)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
    t = Tracer(a)
    status, exit_code, err = "completed", None, None

    def on_alarm(signum, frame):
        raise _Timeout()
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, on_alarm)
        signal.alarm(a.timeout)
    sys.path.insert(0, os.getcwd())
    threading.settrace(t.global_trace)
    sys.settrace(t.global_trace)
    try:
        if a.script:
            sys.argv = [a.script] + rest
            sys.path.insert(0, os.path.dirname(os.path.abspath(a.script)))
            runpy.run_path(a.script, run_name="__main__")
        else:
            sys.argv = [a.module] + rest
            runpy.run_module(a.module, run_name="__main__", alter_sys=True)
    except SystemExit as e:
        exit_code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        status = "exited"
    except _Timeout:
        status = "timeout"
    except BaseException as e:
        status = "exception"
        tb = traceback.extract_tb(sys.exc_info()[2])
        err = {"type": type(e).__name__, "message": safe_repr(str(e), 1000, True),
               "repo_frames": repo_frames([(f[0], f[1], f[2]) for f in tb], t)}
    else:
        exit_code = 0
    finally:
        sys.settrace(None)
        threading.settrace(None)
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
        t.out.close()
    summary = {
        "status": status, "exit_code": exit_code, "uncaught_exception": err,
        "mode": a.mode, "events": t.n, "truncated": t.truncated,
        "seconds": round(time.time() - t.started, 2), "out": a.out,
        "functions_called_in_order": [[k, t.calls[k]] for k in t.call_order[:300]],
        "functions_called_total": len(t.call_order),
        "functions_called_during_imports": [[k, t.import_calls[k]] for k in t.import_order[:300]],
        "functions_called_during_imports_total": len(t.import_order),
        "lines": dict((k, sorted(v.items())) for k, v in list(t.lines.items())[:50]),
        "note": "Only repository code is recorded. Subprocesses are not followed. "
                "Absence of a call in this trace does not show it cannot happen.",
    }
    sys.stdout.flush()
    print("\nTRACE_SUMMARY:" + json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
