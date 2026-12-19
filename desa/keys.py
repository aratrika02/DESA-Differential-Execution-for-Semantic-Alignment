"""Answer keys for DESA tests: schema check and evaluation against a test's observations.

A test prints its observations as JSON ("DESA_RESULT:{...}", via sandbox_tools/desa_obs.py). Its answer key
is a list of expectations, each a check on one named observation:

  {"id": "X1", "kind": "must_change" | "must_not_break" | "must_add",
   "obs": "<observation name>", "on_fix": COND, "on_buggy": COND or null, "note": "..."}

  COND = {"op": OP, "value": ...}
  OP   = eq | ne | in | not_in | contains | not_contains | raises | not_raises | is_none | not_none |
         truthy | falsy | type_is
  "raises": the observation is an exception record {"exception": NAME, "message": ...}; value = NAME or null
            (any exception). "type_is": the observation is {"type": NAME} (an object recorded by type only).

Test-level fields: category (bug_revealing | contract | preservation | other_implementation | reproduction),
level (behaviour | implementation), basis (stated | inferred), evidence (ids), allowed_variation, unspecified.
"""
from typing import Any, Dict, List, Optional, Tuple

OPS = {"eq", "ne", "in", "not_in", "contains", "not_contains", "raises", "not_raises", "is_none", "not_none",
       "truthy", "falsy", "type_is"}
KINDS = {"must_change", "must_not_break", "must_add"}
CATEGORIES = {"bug_revealing", "contract", "preservation", "other_implementation", "reproduction"}
LEVELS = {"behaviour", "implementation"}
BASES = {"stated", "inferred"}
MISSING = object()


def is_exception(v) -> bool:
    return isinstance(v, dict) and "exception" in v and set(v) <= {"exception", "message"}


def check(cond: Optional[dict], obs: Dict[str, Any], name: str) -> Optional[bool]:
    """True / False, or None when the observation is missing or the condition is absent."""
    if not cond:
        return None
    v = obs.get(name, MISSING)
    if v is MISSING:
        return None
    op, want = cond.get("op"), cond.get("value")
    if op == "eq":
        return v == want
    if op == "ne":
        return v != want
    if op == "in":
        return isinstance(want, list) and v in want
    if op == "not_in":
        return isinstance(want, list) and v not in want
    if op == "contains":
        if isinstance(v, str):
            return isinstance(want, str) and want in v
        if isinstance(v, (list, dict)):
            return want in v
        return False
    if op == "not_contains":
        r = check({"op": "contains", "value": want}, obs, name)
        return None if r is None else not r
    if op == "raises":
        return is_exception(v) and (want is None or v.get("exception") == want)
    if op == "not_raises":
        return not is_exception(v)
    if op == "is_none":
        return v is None
    if op == "not_none":
        return v is not None
    if op == "truthy":
        return bool(v) and not is_exception(v)
    if op == "falsy":
        return not v
    if op == "type_is":
        return isinstance(v, dict) and v.get("type") == want
    return None


def validate_key(t: dict) -> List[str]:
    """Problems with a generated test's key (empty list = well formed)."""
    p = []
    if t.get("category") not in CATEGORIES:
        p.append(f"category {t.get('category')!r}")
    if t.get("category") != "reproduction":
        if t.get("level") not in LEVELS:
            p.append(f"level {t.get('level')!r}")
        if t.get("basis") not in BASES:
            p.append(f"basis {t.get('basis')!r}")
        exps = t.get("expectations") or []
        if not exps:
            p.append("no expectations")
        ids = set()
        for e in exps:
            eid = e.get("id")
            if not eid or eid in ids:
                p.append(f"expectation id {eid!r} missing or repeated")
            ids.add(eid)
            if e.get("kind") not in KINDS:
                p.append(f"{eid}: kind {e.get('kind')!r}")
            if not e.get("obs"):
                p.append(f"{eid}: no obs")
            for side in ("on_fix", "on_buggy"):
                c = e.get(side)
                if c is None and side == "on_buggy":
                    continue
                if not isinstance(c, dict) or c.get("op") not in OPS:
                    p.append(f"{eid}: {side} op {None if not isinstance(c, dict) else c.get('op')!r}")
    return p


def evaluate(t: dict, obs: Dict[str, Any]) -> List[dict]:
    """Per expectation: on_fix and on_buggy results on these observations."""
    out = []
    for e in t.get("expectations") or []:
        out.append({"id": e["id"], "kind": e["kind"], "obs": e["obs"], "observed": obs.get(e["obs"], "<missing>"),
                    "on_fix": check(e.get("on_fix"), obs, e["obs"]),
                    "on_buggy": check(e.get("on_buggy"), obs, e["obs"])})
    return out
