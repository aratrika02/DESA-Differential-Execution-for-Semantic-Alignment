"""Read phase-2 traces of one test side by side: buggy / gold / candidate, on BUGGY line numbers.

  python -m desa.show_trace --instance-id ID --test T1 [--run TS] [--fn SUBSTR] [--max-events 80]
Prints, per version: the test's outcome and observations; trace status; noise (run 1 vs run 2 of the same version);
per focus function reached: calls, lines run (buggy numbering; +N = a line the patch added, at patched line N),
distinct return values / exceptions. With --fn: the event-by-event listing of matching focus functions
(arguments, lines with changed locals, data-flow links, return values, in-place changes).
"""
import argparse
import gzip
import json
import re
from collections import OrderedDict
from pathlib import Path

from desa.generate import ROOT, load_cfg
from desa.loop import compress
from desa.patches import to_base

VERSIONS = ("buggy", "gold", "candidate")
ADDR = re.compile(r"0x[0-9a-fA-F]+")


def load_events(path: Path):
    if not path.exists():
        return None
    out = []
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def norm(v):
    return ADDR.sub("0xADDR", json.dumps(v, sort_keys=True, default=str))


def short(v, n=160):
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    s = ADDR.sub("0xADDR", s)
    return s if len(s) <= n else s[:n] + "..."


def base_line(maps, fn, n):
    return to_base(maps, fn.split("::", 1)[0], n)


def caller_label(maps, caller):
    """Caller "file::Qual:LINE" with LINE on buggy numbering (+N = patch-added line)."""
    if not caller:
        return caller
    head, _, ln = caller.rpartition(":")
    if not ln.isdigit():
        return caller
    b = to_base(maps, head.split("::", 1)[0], int(ln))
    return f"{head}:{b if b is not None else '+' + ln}"


def line_label(maps, fn, n):
    b = base_line(maps, fn, n)
    return str(b) if b is not None else f"+{n}"


def noise(ev1, ev2):
    if ev1 is None or ev2 is None:
        return "second run missing"
    k = lambda e: (e.get("ev"), e.get("fn"), e.get("line"))
    s1, s2 = [k(e) for e in ev1], [k(e) for e in ev2]
    if s1 != s2:
        return f"PATH DIFFERS between runs ({len(s1)} vs {len(s2)} events)"
    drop = lambda e: {x: y for x, y in e.items() if x not in ("t",)}      # t: time stamp
    dv = sum(1 for a, b in zip(ev1, ev2) if norm(drop(a)) != norm(drop(b)))
    return "identical" if dv == 0 else f"same path, {dv} events with different values"


def summarize(events, focus, maps):
    per = OrderedDict()
    for e in events:
        fn = e.get("fn")
        if fn not in focus:
            continue
        d = per.setdefault(fn, {"calls": 0, "lines": set(), "plus": set(), "returns": OrderedDict(), "exc": OrderedDict(),
                                "callers": OrderedDict()})
        if e.get("ev") == "call":
            d["calls"] += 1
            if e.get("caller"):
                d["callers"][caller_label(maps, e["caller"])] = 1
        elif e.get("ev") == "line":
            b = base_line(maps, fn, e.get("line"))
            (d["lines"].add(b) if b is not None else d["plus"].add(e.get("line")))
        elif e.get("ev") == "return":
            d["returns"][short(e.get("value"), 100)] = 1
        elif e.get("ev") == "exception":
            d["exc"][short(e.get("exception") or e.get("type") or e, 100)] = 1
    return per


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--test", required=True)
    ap.add_argument("--run")
    ap.add_argument("--fn", help="substring of focus function names: print their events")
    ap.add_argument("--max-events", type=int, default=80)
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    base = ROOT / cfg["paths"]["phase2_out"] / a.instance_id
    d = base / (a.run or (base / "latest.txt").read_text(encoding="utf-8").strip())
    meta = json.loads((d / "focus.json").read_text(encoding="utf-8"))
    focus = set(meta["focus"])
    changed = meta["changed"]
    print(f"{a.instance_id} {a.test}  ({d.name})  focus {len(focus)} functions")
    for v in ("gold", "candidate"):
        print(f"  {v} changes: {sorted(set(changed[v]['base'] + changed[v]['patched']))}")
    data = {}
    for v in VERSIONS:
        p = d / f"{v}.json"
        if not p.exists():
            continue
        res = json.loads(p.read_text(encoding="utf-8"))
        rec = (res.get("inputs") or {}).get(a.test)
        if rec is None:
            continue
        maps = res.get("line_map") or {}
        ev1 = load_events(d / "traces" / v / f"{a.test}.jsonl.gz")
        ev2 = load_events(d / "traces" / v / f"{a.test}__2.jsonl.gz")
        data[v] = (rec, maps, ev1, ev2)
    print()
    for v, (rec, maps, ev1, ev2) in data.items():
        run = rec["runs"][0]
        ts = (rec.get("traced") or {}).get("tracer_summary") or {}
        print(f"== {v}: exit {run['exit_code']}; trace {ts.get('status')}, {len(ev1 or [])} events; noise: {noise(ev1, ev2)}")
        print(f"   observations: {short(run.get('observations'), 400)}")
    print("\n== focus functions reached (lines on BUGGY numbering; +N = patch-added line at patched line N)")
    sums = {v: summarize(ev1 or [], focus, maps) for v, (rec, maps, ev1, ev2) in data.items()}
    fns = list(OrderedDict.fromkeys(f for v in sums for f in sums[v]))
    for fn in fns:
        print(f"\n  {fn}")
        for v in data:
            s = sums[v].get(fn)
            if not s:
                print(f"    {v:9s} not called")
                continue
            lines = compress([x for x in s["lines"] if x is not None])
            plus = ",".join(f"+{x}" for x in sorted(s["plus"]))
            print(f"    {v:9s} calls {s['calls']:3d} | lines {lines}{(' ' + plus) if plus else ''}")
            print(f"    {'':9s} returns {list(s['returns'])[:3]}{' exc ' + str(list(s['exc'])[:2]) if s['exc'] else ''}")
            print(f"    {'':9s} callers {[short(c, 90) for c in list(s['callers'])[:3]]}")
    if a.fn:
        for v, (rec, maps, ev1, ev2) in data.items():
            print(f"\n==== {v}: events of focus functions matching '{a.fn}'")
            n = 0
            for e in ev1 or []:
                fn = e.get("fn", "")
                if fn not in focus or a.fn not in fn:
                    continue
                n += 1
                if n > a.max_events:
                    print("    ...")
                    break
                kind = e.get("ev")
                name = fn.split("::", 1)[1]
                if kind == "call":
                    print(f"  call   {name} <- {short(caller_label(maps, e.get('caller')), 80)} args={short(e.get('args'), 200)}")
                elif kind == "line":
                    extra = ""
                    if e.get("changed"):
                        extra += f" changed={short(e['changed'], 160)}"
                    if e.get("uses"):
                        extra += f" uses={short(e['uses'], 80)}"
                    print(f"  line   {name}:{line_label(maps, fn, e.get('line'))}{extra}")
                elif kind == "return":
                    extra = f" args_changed={short(e['args_changed'], 120)}" if e.get("args_changed") else ""
                    print(f"  return {name} -> {short(e.get('value'), 160)}{extra}")
                elif kind == "exception":
                    print(f"  exc    {name}:{line_label(maps, fn, e.get('line'))} {short(e, 160)}")


if __name__ == "__main__":
    main()
