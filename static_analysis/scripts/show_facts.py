"""Read the relational facts as text instead of as JSON.

    python -m static_analysis.scripts.show_facts django__django-14434
    python -m static_analysis.scripts.show_facts django__django-14434 --arm candidate
    python -m static_analysis.scripts.show_facts django__django-14434 --kind calls
    python -m static_analysis.scripts.show_facts django__django-14434 --changed

WHY THIS EXISTS
---------------
`codeql_facts.json` is 76 KB for 111 facts. Almost none of that is the
finding: each fact carries a span, a provenance record and a tool version,
and every qualified name is written in full --
`django.db.backends.base.schema.BaseDatabaseSchemaEditor._create_unique_sql`
is 68 characters, repeated on nearly every row.

So the JSON is the right storage format and the wrong reading format. This
prints one line per fact, grouped by kind, with the shared module prefix
lifted out and stated once at the top.

WHAT IT DOES NOT DO
-------------------
It never shortens a name to something ambiguous. `_index_columns` exists in
both `db.backends.base.schema` and `db.backends.postgresql.schema`, and
`__init__` exists in four classes in the same fact set -- a display that
collapses those is worse than the raw JSON, because it invents agreement
that is not there. Only a prefix shared by EVERY name on screen is removed,
and the prefix is printed.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

ARMS = ("base", "gold", "candidate")

# Reading order: the relation kinds that answer "how does this code connect to
# the rest of the program" first, the bulk kinds last.
KIND_ORDER = [
    "calls", "passes", "controls", "may_flow_to", "statically_reachable_from",
    "reads", "writes", "depends_on",
]


def common_prefix(names: list[str]) -> str:
    """The longest dotted prefix shared by every name, or ''.

    Dotted, not character-wise: cutting `django.db.backends.b` mid-segment
    would produce names that look like typos.
    """
    if len(names) < 2:
        return ""
    parts = [n.split(".") for n in names]
    shared: list[str] = []
    for position in range(min(len(p) for p in parts) - 1):
        segment = parts[0][position]
        if all(p[position] == segment for p in parts):
            shared.append(segment)
        else:
            break
    return ".".join(shared) + "." if shared else ""


def shorten(name: str, prefix: str) -> str:
    return name[len(prefix):] if prefix and name.startswith(prefix) else name


def clean(attrs: dict) -> dict:
    """Trim constant noise from attribute values, for display only.

    Every call type CodeQL reports begins `CallType`, so the prefix carries no
    information on screen. Dropped here and nowhere else: the stored fact keeps
    the value verbatim, because attributes are part of fact identity and a
    display convenience must never change what two runs compare.
    """
    return {
        key: (value[len("CallType"):] if key == "calltype" and value.startswith("CallType")
              else value)
        for key, value in attrs.items()
    }


def attrs_text(attrs: dict, skip: tuple = ()) -> str:
    shown = {k: v for k, v in sorted(attrs.items()) if k not in skip}
    return "  [" + ", ".join(f"{k}={v}" for k, v in shown.items()) + "]" if shown else ""


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def changed_identities(static: Path, arm: str) -> set[tuple] | None:
    """Facts in `arm` that are not in `base`, by identity.

    Identity here must match `Fact.identity()` -- kind, subject, object,
    relation, attrs -- because that is what the differ compares. Anything
    looser would report facts as changed when only their span moved.
    """
    if arm == "base":
        return None
    base = {_identity(f) for f in load(static / "base" / "codeql_facts.json")}
    return {_identity(f) for f in load(static / arm / "codeql_facts.json")} - base


def changed_symbols(static: Path, arm: str) -> list[str]:
    """Which symbols THIS arm changed, as LibCST sees it.

    Printed for every arm, not only when facts differ. Without it the two arms
    arrive in different shapes: the candidate's symbol appears as the subject
    of its `reads` rows, while gold -- whose relational delta is empty -- names
    no symbol at all, and a reader has to work out where gold's patch landed by
    cross-referencing constructor names against the call map. Symmetry is the
    rule the pack design already states: a field present for one arm and absent
    for the other turns the comparison into a comparison of presentation.

    `defines` facts ONLY. That filter is load-bearing, and it is the same trap
    `cli._changed_symbols` documents: once relational facts are folded into
    `diff`, an inbound call fact has the CALLER as its subject, so reading
    every subject out of delta.json would report callers of the patch as
    symbols the patch changed.
    """
    delta = static / arm / "delta.json"
    if delta.exists():
        payload = json.loads(delta.read_text(encoding="utf-8"))
        found = {
            f["subject"]["qname"]
            for f in payload.get("added", []) + payload.get("removed", [])
            if f.get("kind") == "defines"
        }
        found |= {m["subject"] for m in payload.get("modified", [])
                  if m.get("kind") == "defines"}
    else:
        # `diff` has not run. Fall back to the body hashes themselves, which is
        # authoritative but parses two 13 MB fact files.
        found = _from_body_hashes(static, arm)

    # Leaves only: a class counts as changed whenever a method inside it
    # changes, and reporting both would put the container on every line.
    real = {q for q in found if ".<" not in q}
    return sorted(q for q in found
                  if not any(o != q and o.startswith(q + ".") for o in real))


def _from_body_hashes(static: Path, arm: str) -> set[str]:
    def bodies(which: str) -> dict[str, str]:
        return {
            f["subject"]["qname"]: f.get("attrs", {}).get("semantic_body_hash", "")
            for f in load(static / which / "libcst_facts.json")
            if f["kind"] == "defines"
        }

    base, current = bodies("base"), bodies(arm)
    return ({q for q, h in current.items() if q in base and base[q] != h}
            | (set(current) - set(base)))


def _identity(fact: dict) -> tuple:
    return (
        fact["kind"],
        fact["subject"]["qname"],
        (fact.get("object") or {}).get("qname"),
        fact.get("relation", ""),
        tuple(sorted((fact.get("attrs") or {}).items())),
    )


def show(instance_id: str, arm: str, outputs: Path, kind_filter: str | None,
         only_changed: bool, full: bool) -> int:
    static = Path(outputs) / "static" / instance_id
    facts_path = static / arm / "codeql_facts.json"
    if not facts_path.exists():
        raise SystemExit(
            f"no relational facts for {instance_id} / {arm}\n"
            f"run: python -m static_analysis.cli relate {instance_id}"
        )

    facts = load(facts_path)
    gaps = load(static / arm / "codeql_gaps.json")
    meta = json.loads((static / arm / "codeql_meta.json").read_text(encoding="utf-8"))

    new = changed_identities(static, arm)
    if only_changed:
        if new is None:
            raise SystemExit("--changed compares against base; pick --arm gold or candidate")
        facts = [f for f in facts if _identity(f) in new]
    if kind_filter:
        facts = [f for f in facts if f["kind"] == kind_filter]

    names = [f["subject"]["qname"] for f in facts]
    names += [f["object"]["qname"] for f in facts if f.get("object")]
    prefix = "" if full else common_prefix(names)

    by_kind: dict[str, list[dict]] = defaultdict(list)
    for fact in facts:
        by_kind[fact["kind"]].append(fact)

    print(f"== {instance_id} / {arm}")
    print(f"   {len(facts)} fact(s), {len(gaps)} gap(s), "
          f"{meta.get('tool')} {meta.get('tool_version', '')}")

    # Which symbols THIS arm changed -- always, for every arm, whether or not
    # any relational fact moved.
    if arm == "base":
        print("   changed symbols: none -- this is the unpatched baseline")
    else:
        mine = changed_symbols(static, arm)
        print(f"   changed symbols ({arm}): "
              + (", ".join(shorten(s, prefix) for s in mine) if mine else "none"))

    # Kept separate from the line above, and relabelled, because the two mean
    # different things: seeds are the UNION across both arms and are queried in
    # every arm, so they name the other arm's site too.
    print(f"   seeds queried (both arms): "
          f"{', '.join(shorten(s, prefix) for s in meta.get('seeds', []))}")
    if prefix:
        print(f"   names below are relative to  {prefix}")
    if new is not None and not only_changed:
        print(f"   {len(new)} of these are NOT in base (marked +)")
    print()

    for kind in KIND_ORDER + sorted(set(by_kind) - set(KIND_ORDER)):
        rows = by_kind.get(kind)
        if not rows:
            continue
        print(f"   {kind}  ({len(rows)})")
        # Grouped by subject, because the subject repeats on nearly every row
        # -- 14 of django-14434's 20 call facts have the same 68-character
        # caller. Printing it once per group is the difference between a table
        # you can scan and a wall you cannot.
        grouped: dict[str, list[dict]] = defaultdict(list)
        for fact in rows:
            grouped[fact["subject"]["qname"]].append(fact)

        for subject in sorted(grouped):
            print(f"       {shorten(subject, prefix)}")
            entries = sorted(grouped[subject],
                             key=lambda f: (f.get("object") or {}).get("qname") or "")
            rendered = []
            for fact in entries:
                obj = shorten(fact["object"]["qname"], prefix) if fact.get("object") else ""
                mark = "+" if new is not None and _identity(fact) in new else " "
                rendered.append((mark, obj, attrs_text(clean(fact.get("attrs", {})))))
            width = max((len(o) for _, o, _ in rendered), default=0)
            for mark, obj, extra in rendered:
                print(f"         {mark} -> {obj:<{width}}{extra}")
        print()

    if gaps:
        print("   gaps -- what could not be seen:")
        for gap in gaps:
            print(f"       [{gap['severity']}] {gap['scope']}: {gap['reason'][:140]}")
        print()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance_id")
    parser.add_argument("--arm", choices=ARMS, default="base")
    parser.add_argument("--kind", default=None, help="show only this fact kind")
    parser.add_argument("--changed", action="store_true",
                        help="only facts this arm has that base does not")
    parser.add_argument("--full", action="store_true",
                        help="do not shorten qualified names")
    parser.add_argument("--outputs", default="outputs", type=Path)
    args = parser.parse_args(argv)
    return show(args.instance_id, args.arm, args.outputs, args.kind,
                args.changed, args.full)


if __name__ == "__main__":
    raise SystemExit(main())
