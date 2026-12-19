"""Focused function set for py-tracer, from OUR trace of the same script (patch-blind). Python 3.6+.
Functions whose name ends with a hint ("Class.method" or "function"), plus their direct callers, converted
to py-tracer's names ("pkg.module:Class.method").
usage: python focus_set.py OURS_TRACE.jsonl hint1,hint2 OUT.json"""
import json
import sys


def to_pytracer(key):
    # "django/db/backends/base/schema.py::BaseDatabaseSchemaEditor._create_unique_sql[:123]"
    path, _, name = key.partition("::")
    if name and ":" in name and name.rsplit(":", 1)[1].isdigit():
        name = name.rsplit(":", 1)[0]
    mod = path[:-3] if path.endswith(".py") else path
    if mod.endswith("/__init__"):
        mod = mod[: -len("/__init__")]
    return mod.replace("/", ".") + ":" + name


def main():
    path, hints, out = sys.argv[1], [h for h in sys.argv[2].split(",") if h], sys.argv[3]
    found, focus = set(), set()
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("ev") != "call":
                continue
            fn = e.get("fn", "")
            name = fn.split("::")[-1]
            for h in hints:
                if name == h or name.endswith("." + h):
                    found.add(h)
                    focus.add(to_pytracer(fn))
                    if e.get("caller"):
                        focus.add(to_pytracer(e["caller"]))
    with open(out, "w") as fh:
        json.dump(sorted(focus), fh)
    print("FOCUS:" + json.dumps({"functions": sorted(focus), "hints_found": sorted(found),
                                 "hints_missing": sorted(set(hints) - found)}))


if __name__ == "__main__":
    main()
