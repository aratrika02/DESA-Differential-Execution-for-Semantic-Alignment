"""Path signature of one traced run (runs inside the sandbox; Python 3.6+).

Reads our tracer's function-mode trace (with --state-functions on the focus functions) and prints
PATH:{"functions": [...], "focus_lines": [...], "focus_callers": [...], "callers_of_focus": [...]}
  functions        every repo function called ("file::Qual")
  focus_lines      "file::Qual:LINE" for each line run inside a focus function
  focus_callers    "CALLER_KEY:LINE -> file::Qual": each call site that entered a focus function
  callers_of_focus the caller functions themselves ("file::Qual", no line), for widening the focus set
usage: python path_sig.py TRACE.jsonl FOCUS.json"""
import json
import sys


def main():
    path, focus = sys.argv[1], set(json.load(open(sys.argv[2])))
    funcs, lines, edges, callers = set(), set(), set(), set()
    events = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            ev, fn = e.get("ev"), e.get("fn")
            if not fn:
                continue
            events += 1
            if ev == "call":
                funcs.add(fn)
                if fn in focus and e.get("caller"):
                    edges.add(e["caller"] + " -> " + fn)
                    c = e["caller"].rsplit(":", 1)[0]
                    if not c.endswith("::<module>"):
                        callers.add(c)
            elif ev == "line" and fn in focus and e.get("line") is not None:
                lines.add("%s:%d" % (fn, e["line"]))
    sys.stdout.write("PATH:" + json.dumps({"functions": sorted(funcs), "focus_lines": sorted(lines),
                                           "focus_callers": sorted(edges), "callers_of_focus": sorted(callers),
                                           "events": events}) + "\n")


if __name__ == "__main__":
    main()
