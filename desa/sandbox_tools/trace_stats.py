"""Stream a trace file (ours or py-tracer) and report how much state it captured. Python 3.6+.
usage: python trace_stats.py ours|pytracer FILE [function-suffix,...]"""
import json
import re
import sys

OURS_OPAQUE = re.compile(r"^<[\w.]+ at 0x[0-9a-fA-F]+>$")
PY_NONSER = re.compile(r"^<[\w.]+>$")


def norm_name(n):
    n = n.split("::")[-1]
    n = n.split(":")[-1]
    return n


def opaque_ours(v):
    if isinstance(v, str):
        return bool(OURS_OPAQUE.match(v))
    if isinstance(v, dict):                       # --snapshot: an object shown without any field
        return set(v.keys()) <= {"@type", "@id", "@ref", "@len"}
    return False


def opaque_pytracer(v):
    if isinstance(v, str):
        return bool(PY_NONSER.match(v))
    if isinstance(v, dict):
        return set(v.keys()) <= {"py/object", "py/type"}
    return False


def short(v, n=400):
    s = json.dumps(v, default=str)
    return s if len(s) <= n else s[:n] + "...[%d chars]" % len(s)


def main():
    kind, path = sys.argv[1], sys.argv[2]
    wanted = [w for w in (sys.argv[3].split(",") if len(sys.argv) > 3 else []) if w]
    st = {"events": 0, "by_type": {}, "values": 0, "values_opaque": 0, "line_state_values": 0,
          "line_state_opaque": 0, "functions": set(), "samples": {}, "bad_lines": 0}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                st["bad_lines"] += 1
                continue
            st["events"] += 1
            if kind == "ours":
                t = e.get("ev")
                fn = e.get("fn", "")
                vals = list((e.get("args") or {}).values()) if t == "call" else (
                    [e.get("value")] if t == "return" and "value" in e else [])
                op = sum(1 for v in vals if opaque_ours(v))
            else:
                t = e.get("event_type")
                fn = e.get("function_name", "")
                if t == "Function":
                    vals = list((e.get("parameters") or {}).values())
                elif t == "Return":
                    vals = [e.get("return_value")]
                else:
                    vals = []
                op = sum(1 for v in vals if opaque_pytracer(v))
                if t == "Line":
                    sv = list((e.get("seen_variables") or {}).values())
                    st["line_state_values"] += len(sv)
                    st["line_state_opaque"] += sum(1 for v in sv if opaque_pytracer(v))
            st["by_type"][t] = st["by_type"].get(t, 0) + 1
            st["values"] += len(vals)
            st["values_opaque"] += op
            if t in ("call", "Function"):
                nn = norm_name(fn)
                st["functions"].add(nn)
                for w in wanted:
                    if nn.endswith(w) and w not in st["samples"]:
                        st["samples"][w] = {"function": fn,
                                            "args": short(e.get("args") if kind == "ours" else e.get("parameters"))}
    st["functions_count"] = len(st["functions"])
    st["functions"] = sorted(st["functions"])[:5000]
    print("STATS:" + json.dumps(st))


if __name__ == "__main__":
    main()
