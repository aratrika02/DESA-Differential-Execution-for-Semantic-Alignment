"""Observation helper for DESA tests (runs inside the sandbox; Python 3.6+).

    from desa_obs import case, observe
    r = case("where_scalar_x", lambda: xr.where(cond, 1, y, keep_attrs=True))   # return value or exception
    observe("attrs", dict(r.attrs) if r is not None else None)                 # any plain value

At exit the script prints one line: DESA_RESULT:{json}. Values are converted to plain JSON without calling
repr / str on arbitrary objects: basic types and containers as they are, numpy values via .tolist(), other
objects as {"type": NAME}. Memory addresses in strings are replaced by 0xADDR.
"""
import atexit
import json
import re
import sys

_OBS = {}
_ADDR = re.compile(r"0x[0-9a-fA-F]+")


def _plain(v, depth=0):
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, str):
        return _ADDR.sub("0xADDR", v)
    if depth >= 5:
        return {"type": type(v).__name__}
    if isinstance(v, (list, tuple)):
        return [_plain(x, depth + 1) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x, depth + 1) for k, x in v.items()}
    if isinstance(v, (set, frozenset)):
        return sorted((_plain(x, depth + 1) for x in v), key=lambda x: json.dumps(x, sort_keys=True))
    mod = type(v).__module__ or ""
    if mod.split(".")[0] == "numpy" and hasattr(v, "tolist"):
        try:
            return _plain(v.tolist(), depth + 1)
        except Exception:
            pass
    return {"type": type(v).__name__}


def observe(name, value):
    _OBS[name] = _plain(value)
    return value


def case(name, fn):
    """Run fn(); record its return value, or the exception it raised. Returns the value (None on exception)."""
    try:
        r = fn()
    except Exception as e:
        _OBS[name] = {"exception": type(e).__name__, "message": _ADDR.sub("0xADDR", str(e))[:500]}
        return None
    _OBS[name] = _plain(r)
    return r


@atexit.register
def _emit():
    sys.stdout.write("\nDESA_RESULT:" + json.dumps(_OBS, sort_keys=True) + "\n")
    sys.stdout.flush()
