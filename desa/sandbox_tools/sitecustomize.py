# DESA side-effect probe (loaded through PYTHONPATH in every run of the tracer check; Python 3.6+).
# Counts Django SQL executions and QuerySet evaluations, so a tracer that evaluates objects while
# recording them (e.g. by pickling a QuerySet) shows up as extra queries compared with the plain run.
# The directory this file lives in contains "site-packages" in its path, so py-tracer does not trace it.
import atexit
import builtins
import json
import sys

_COUNTS = {"sql_execute": 0, "queryset_evaluations": 0}
_STATE = {"patched": False}
_ORIG_IMPORT = builtins.__import__


def _try_patch():
    if _STATE["patched"]:
        return
    u = sys.modules.get("django.db.backends.utils")
    q = sys.modules.get("django.db.models.query")
    if u is None or q is None:
        return
    cw = getattr(u, "CursorWrapper", None)
    qs = getattr(q, "QuerySet", None)
    if cw is None or qs is None or not hasattr(qs, "_fetch_all"):
        return                                  # module still initialising
    _STATE["patched"] = True
    orig_execute, orig_many, orig_fetch = cw.execute, cw.executemany, qs._fetch_all

    def execute(self, *a, **k):
        _COUNTS["sql_execute"] += 1
        return orig_execute(self, *a, **k)

    def executemany(self, *a, **k):
        _COUNTS["sql_execute"] += 1
        return orig_many(self, *a, **k)

    def _fetch_all(self):
        if getattr(self, "_result_cache", None) is None:
            _COUNTS["queryset_evaluations"] += 1
        return orig_fetch(self)

    cw.execute, cw.executemany, qs._fetch_all = execute, executemany, _fetch_all


def _import(name, globals=None, locals=None, fromlist=(), level=0):
    m = _ORIG_IMPORT(name, globals, locals, fromlist, level)
    if not _STATE["patched"]:
        try:
            _try_patch()
        except Exception:
            pass
    return m


builtins.__import__ = _import


@atexit.register
def _report():
    try:
        _try_patch()
    except Exception:
        pass
    d = dict(_COUNTS)
    d["django_patched"] = _STATE["patched"]
    sys.stderr.write("\nDESA_PROBE:" + json.dumps(d) + "\n")
    sys.stderr.flush()
