"""Stage 2: patch code that skips a parent class's implementation.

`super(ModelOperation, self).reduce(...)` written inside `AlterUniqueTogether`
starts the method lookup AFTER `ModelOperation`.  Every class from the
immediate parent up to and including `ModelOperation` that defines `reduce` is
skipped: what those methods did for this class no longer runs, although the
base code ran it.  (`super().reduce()` and `super(AlterUniqueTogether, self)`
skip nothing.)

The parent path is followed through each class's FIRST base, which is the
method-resolution order for single inheritance; a class name that is not
unique (and not in the same module) stops the walk, so nothing is claimed
past an ambiguous step.  Only calls the patch ADDED are checked.
"""

from __future__ import annotations

import re

SUPER_CALL = re.compile(r"^super\(\s*([A-Za-z_][\w.]*)\s*,\s*(?:self|cls)\s*\)\s*\.\s*(\w+)$")
MAX_CHAIN = 8


def _short_base(base: str) -> str:
    return re.sub(r"\[.*$", "", base).rsplit(".", 1)[-1]


def _first_base_chain(cls, index) -> list:
    chain, current, seen = [], cls, {cls.qname}
    for _ in range(MAX_CHAIN):
        if not current.bases:
            break
        candidates = index.classes_named(_short_base(current.bases[0]))
        if len(candidates) != 1:
            candidates = [c for c in candidates if c.module == current.module]
            if len(candidates) != 1:
                break
        parent = candidates[0]
        if parent.qname in seen:
            break
        chain.append(parent)
        seen.add(parent.qname)
        current = parent
    return chain


def skipped_implementations(records: list[dict], footprint: dict, index) -> list[dict]:
    sites = {s["id"]: s for s in footprint["sites"]}
    out: dict[tuple, dict] = {}
    for record in records:
        placement = sites.get(record["site"], {}).get("placement", {})
        if placement.get("container_kind") != "class":
            continue
        cls = next((c for c in index.by_qname.get(placement["container"], ())
                    if c.kind == "class"), None)
        if cls is None:
            continue
        for effect in record["effects_added"]:
            match = SUPER_CALL.match(effect.get("callee") or "") if effect["kind"] == "call" else None
            if not match:
                continue
            start, method = match.group(1).rsplit(".", 1)[-1], match.group(2)
            if start == cls.name:
                continue
            chain = _first_base_chain(cls, index)
            names = [c.name for c in chain]
            if start not in names:
                continue
            skipped = [m for c in chain[:names.index(start) + 1]
                       for m in index.by_qname.get(f"{c.qname}.{method}", ())]
            if skipped:
                out[(record["site"], effect["callee"])] = {
                    "site": record["site"], "symbol": record["symbol"],
                    "call": effect["callee"], "method": method,
                    "skipped": [{"qname": m.qname, "stable_id": m.stable_id} for m in skipped],
                    "confidence": "possible",
                }
    return [out[k] for k in sorted(out)]
