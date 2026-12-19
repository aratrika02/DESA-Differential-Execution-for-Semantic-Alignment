"""What py-tracer's full mode adds over its focused mode, on the same script. Python 3.6+.
usage: python compare_focus_full.py FOCUS_TRACE.jsonl FULL_TRACE.jsonl FOCUS_LIST.json

Each event of the FULL trace is put in one region, by the call stack rebuilt from Function / Return events:
  focus        the event belongs to a focus function (a hint function or a direct caller)
  below_focus  not a focus function, but called (directly or deeper) from one: callees focus mode skips
  outside      everything else (setup, script code, unrelated library code)
Reported: events, distinct functions, values and exceptions per region (what full adds = below_focus + outside),
and, for the focus functions, whether both traces recorded the same calls with the same arguments, return
values and line states (the i-th call in one trace against the i-th call in the other). Addresses (0x...) are
ignored when comparing values; caller names are not compared (focus mode reports the nearest focus function)."""
import hashlib
import json
import re
import sys

ADDR = re.compile(r"0x[0-9a-fA-F]+")
NONSER = re.compile(r"^<[\w.]+>$")
REGIONS = ("focus", "below_focus", "outside")


def opaque(v):
    if isinstance(v, str):
        return bool(NONSER.match(v))
    if isinstance(v, dict):
        return set(v.keys()) <= {"py/object", "py/type"}
    return False


def digest(v):
    s = ADDR.sub("0xADDR", json.dumps(v, sort_keys=True, default=str))
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()[:16]


def events(path):
    bad = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except ValueError:
                bad += 1


def calls_of(path, focus, full_mode, acc=None):
    """Per focus function, the list of its calls as digests {args, ret, lines, n_lines}. In full mode also
    fills acc with the region statistics."""
    calls = {}
    stack = []                 # (function, record or None, inside_focus)
    for e in events(path):
        t, fn = e.get("event_type"), e.get("function_name") or ""
        if t == "Function":
            parent_inside = stack[-1][2] if stack else False
            rec = None
            if fn in focus:
                rec = {"args": digest(e.get("parameters")), "lines": hashlib.sha1(), "n_lines": 0, "ret": None}
                calls.setdefault(fn, []).append(rec)
            stack.append((fn, rec, parent_inside or fn in focus))
            cur, inside = fn, parent_inside or fn in focus
        else:
            cur = stack[-1][0] if stack else "<module>"
            inside = stack[-1][2] if stack else False
            rec = stack[-1][1] if stack else None
            if rec is not None and t == "Line":
                rec["n_lines"] += 1
                rec["lines"].update((str(e.get("line_number")) + digest(e.get("seen_variables"))).encode())
            if rec is not None and t == "Return":
                rec["ret"] = digest(e.get("return_value"))
        if full_mode:
            region = "focus" if cur in focus else ("below_focus" if inside else "outside")
            a = acc[region]
            a["events"] += 1
            if t == "Function":
                a["functions"].add(fn)
                vals = list((e.get("parameters") or {}).values())
            elif t == "Return":
                vals = [e.get("return_value")]
            else:
                vals = []
            a["call_return_values"] += len(vals)
            a["call_return_informative"] += sum(1 for v in vals if not opaque(v))
            if t == "Line":
                sv = list((e.get("seen_variables") or {}).values())
                a["line_state_values"] += len(sv)
                a["line_state_informative"] += sum(1 for v in sv if not opaque(v))
            if t == "Exception":
                k = str(e.get("exception_type"))
                a["exceptions"][k] = a["exceptions"].get(k, 0) + 1
                if len(a["exception_examples"]) < 5:
                    a["exception_examples"].append({"type": k, "function": cur, "line": e.get("line_number"),
                                                    "value": str(e.get("exception_value"))[:200]})
        if t == "Return" and stack:
            stack.pop()
    for recs in calls.values():
        for r in recs:
            r["lines"] = r["lines"].hexdigest()[:16]
    return calls


def main():
    focus_trace, full_trace, focus_list = sys.argv[1:4]
    with open(focus_list) as fh:
        focus = set(json.load(fh))
    acc = {r: {"events": 0, "functions": set(), "call_return_values": 0, "call_return_informative": 0,
               "line_state_values": 0, "line_state_informative": 0, "exceptions": {}, "exception_examples": []}
           for r in REGIONS}
    cf = calls_of(focus_trace, focus, False)
    cu = calls_of(full_trace, focus, True, acc)
    total = sum(acc[r]["events"] for r in REGIONS) or 1
    regions = {}
    for r in REGIONS:
        a = dict(acc[r])
        a["functions_count"] = len(a["functions"])
        a["functions"] = sorted(a["functions"])[:30]
        a["events_share"] = round(a["events"] / total, 3)
        a["exceptions"] = dict(sorted(a["exceptions"].items(), key=lambda kv: -kv[1])[:10])
        regions[r] = a
    agree = {"functions": 0, "calls_focus": 0, "calls_full": 0, "calls_compared": 0, "same_args": 0,
             "same_return": 0, "same_lines": 0, "same_all": 0, "per_function": []}
    for fn in sorted(set(cf) | set(cu)):
        a, b = cf.get(fn, []), cu.get(fn, [])
        n = min(len(a), len(b))
        sa = sum(1 for x, y in zip(a, b) if x["args"] == y["args"])
        sr = sum(1 for x, y in zip(a, b) if x["ret"] == y["ret"])
        sl = sum(1 for x, y in zip(a, b) if x["lines"] == y["lines"] and x["n_lines"] == y["n_lines"])
        sall = sum(1 for x, y in zip(a, b) if x["args"] == y["args"] and x["ret"] == y["ret"]
                   and x["lines"] == y["lines"] and x["n_lines"] == y["n_lines"])
        agree["functions"] += 1
        for k, v in (("calls_focus", len(a)), ("calls_full", len(b)), ("calls_compared", n), ("same_args", sa),
                     ("same_return", sr), ("same_lines", sl), ("same_all", sall)):
            agree[k] += v
        if len(agree["per_function"]) < 30:
            agree["per_function"].append({"function": fn, "calls_focus": len(a), "calls_full": len(b),
                                          "same_args": sa, "same_return": sr, "same_lines": sl})
    out = {"focus_list": len(focus), "focus_functions_in_focus_trace": len(set(cf)),
           "focus_functions_in_full_trace": len(set(cu)),
           "focus_functions_never_recorded": sorted(focus - set(cf) - set(cu))[:30],
           "regions": regions, "agreement": agree}
    print("COMPARE:" + json.dumps(out))


if __name__ == "__main__":
    main()
