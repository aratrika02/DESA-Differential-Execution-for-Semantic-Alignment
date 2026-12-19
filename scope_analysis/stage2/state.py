"""Stage 2.4: attribute slots a patch changed, and who else uses them.

A SLOT is `Owner.attribute`, e.g. `QuerySet._iterable_class`.  Owners come
from the effects of edited code:

    self.x inside a method of class C        owner C          definite
    anything else (clone.x, value.x)          owner unknown    weak

For every changed slot, unchanged base code that reads or writes the same
attribute is listed with its own confidence:

    definite  `self.x` in the owner class itself
    possible  `self.x` in a subclass or base class of the owner, or -- for an
              unresolved owner -- in the class of the edited code that wrote it
    weak      the attribute name only (`obj.x`, `getattr(obj, "x")`)

An unresolved owner whose attribute unchanged base code already writes as
`self.x` is marked `exists_in_base` (with `owner_by_name`): the attribute is
not new, even though which object `clone.x` refers to is not proven.

This connects code with no call edge between them: a write in one method and
a read in another.  It is name-based static evidence -- `possible` and `weak`
hits may be false; a missing hit is not proof of no use (dynamic access is
reported as a coverage gap in effects.py).
"""

from __future__ import annotations

import re

MAX_HITS_PER_SLOT = 250          # stored in full for later stages; logs show a few
SLOT_KINDS = {"attribute_write", "attribute_mutate", "attribute_delete"}
RANK = {"definite": 0, "possible": 1, "weak": 2}


SIMPLE_NAME = re.compile(r"[A-Za-z_]\w*")


def changed_slots(site_records: list[dict], sites_by_id: dict) -> list[dict]:
    slots: dict[tuple, dict] = {}
    for record in site_records:
        site = sites_by_id.get(record["site"], {})
        base_writes = {tuple(w) for w in record.get("base_writes", [])}
        for change, effects in (("added", record["effects_added"]),
                                ("removed", record["effects_removed"])):
            for effect in effects:
                if effect["kind"] not in SLOT_KINDS:
                    continue
                owner = effect.get("owner")
                key = (owner or "?", effect["attribute"])
                slot = slots.setdefault(key, {
                    "slot": f"{(owner or '?').rsplit('.', 1)[-1]}.{effect['attribute']}",
                    "owner": owner, "attribute": effect["attribute"],
                    "owner_confidence": effect.get("owner_confidence", "weak"),
                    "changes": [],
                })
                placement = site.get("placement", {})
                writer = placement["container"] if placement.get("container_kind") == "class" \
                    else None
                slot["changes"].append({
                    "site": record["site"], "symbol": record["symbol"], "change": change,
                    "kind": effect["kind"], "target": effect.get("target"),
                    "value": effect.get("value"), "guarded": bool(effect["guards"]),
                    "owner_confidence": effect.get("owner_confidence", "weak"),
                    # the base version of this same definition already wrote it
                    "previously_written_here": (effect.get("base"), effect["attribute"]) in base_writes,
                    "writer_class": writer,
                    "base": effect.get("base"),
                })
    _fold_unresolved(slots)
    out = []
    for key in sorted(slots):
        slot = slots[key]
        slot["writer_classes"] = sorted({c["writer_class"] for c in slot["changes"]
                                         if c["writer_class"]})
        for change in slot["changes"]:
            del change["writer_class"]
            del change["base"]
        out.append(slot)
    return out


def _fold_unresolved(slots: dict) -> None:
    """`clone._fields = ...` inside a QuerySet method has no certain owner, but
    when the same patch also writes `self._fields` in QuerySet, the two are
    almost certainly one slot.  Such writes move into the known slot, marked
    owner `possible`; writes from anywhere else stay under `?.attribute`."""
    for key in [k for k in slots if k[0] == "?"]:
        unresolved = slots[key]
        attribute = key[1]
        kept = []
        for change in unresolved["changes"]:
            # Only a plain local (`clone._fields`) may be the writer's own type;
            # `clone.query._fields` is an attribute of some OTHER object.
            simple = bool(change["base"]) and SIMPLE_NAME.fullmatch(change["base"])
            target = slots.get((change["writer_class"], attribute)) \
                if change["writer_class"] and simple else None
            if target is not None:
                target["changes"].append({**change, "owner_confidence": "possible"})
            else:
                kept.append(change)
        if kept:
            unresolved["changes"] = kept
        else:
            del slots[key]


def _class_family(owner: str, index) -> tuple[set[str], set[str]]:
    """(subclass short names, base-class short names) of an owner class."""
    short = owner.rsplit(".", 1)[-1]
    subclasses, frontier = set(), {short}
    for _ in range(3):                       # bounded depth
        nxt = set()
        for name in frontier:
            nxt |= index.children.get(name, set())
        nxt -= subclasses | {short}
        subclasses |= nxt
        frontier = nxt
    bases = set()
    for cls in index.by_qname.get(owner, ()):
        for base in cls.bases:
            bases.add(re.sub(r"\[.*$", "", base).rsplit(".", 1)[-1])
    return subclasses, bases


def slot_users(slots: list[dict], index, texts, edited_ids: set[str],
               file_role) -> list[dict]:
    """For each slot, unchanged base code that reads or writes the attribute."""
    files = index.files
    for slot in slots:
        attr = slot["attribute"]
        if len(attr) < 2:
            slot["users"] = {"status": "not_searched", "reason": "attribute name too short"}
            continue
        access = re.compile(r"([A-Za-z_][\w]*(?:\(\))?)\s*\.\s*" + re.escape(attr) + r"\b(.{0,4})")
        dynamic = re.compile(r"\b(getattr|setattr|hasattr|delattr)\(\s*([A-Za-z_]\w*)\s*,\s*['\"]"
                             + re.escape(attr) + r"['\"]")
        relevant = set(slot.get("relevant_modes") or ("reads", "writes"))
        owner = slot["owner"]
        subclasses, bases = _class_family(owner, index) if owner else (set(), set())
        owner_short = owner.rsplit(".", 1)[-1] if owner else None
        writer_classes = set(slot["writer_classes"])
        hits: dict[str, dict] = {}
        counts = {"definite": 0, "possible": 0, "weak": 0}
        within_edited = 0
        self_writers: set[str] = set()       # classes whose own code writes self.<attr>
        for file in files:
            raw = texts.raw(file)
            if attr not in raw:
                continue
            for number, line in enumerate(texts.lines(file), 1):
                if attr not in line:
                    continue
                found = []
                for m in access.finditer(line):
                    tail = m.group(2)
                    is_write = bool(re.match(r"\s*([+\-*/%|&^]|//|<<|>>|\*\*)?=(?!=)", tail)) \
                        or bool(re.match(r"\s*del\b", line[:m.start()].split(";")[-1].strip() + " "))
                    found.append((m.group(1), "writes" if is_write else "reads"))
                for m in dynamic.finditer(line):
                    found.append((m.group(2), "writes" if m.group(1) in {"setattr", "delattr"}
                                  else "reads"))
                found = [(name, mode) for name, mode in found if mode in relevant]
                if not found:
                    continue
                symbol = index.innermost(file, number, named_only=True)
                if symbol is None:
                    continue
                if symbol.stable_id in edited_ids:
                    within_edited += 1
                    continue
                container = symbol.container if symbol.kind != "class" else symbol.qname
                container_short = container.rsplit(".", 1)[-1]
                for base_name, mode in found:
                    via_self = base_name in {"self", "cls"}
                    if via_self and mode == "writes" and container:
                        self_writers.add(container)
                    if owner and base_name == owner_short:
                        confidence, why = "definite", f"{owner_short}.{attr} (class name)"
                    elif owner and base_name in subclasses and base_name[:1].isupper():
                        # `Sub.attr` sees the owner's value unless Sub overrides it;
                        # `Base.attr` is the base class's own value, never the owner's.
                        confidence, why = "possible", f"{base_name}.{attr} (subclass name)"
                    elif owner and via_self and container == owner:
                        confidence, why = "definite", f"self.{attr} in {owner_short}"
                    elif owner and via_self and container_short in subclasses:
                        confidence, why = "possible", f"self.{attr} in subclass {container_short}"
                    elif owner and via_self and container_short in bases:
                        confidence, why = "possible", f"self.{attr} in base class {container_short}"
                    elif not owner and via_self and container in writer_classes:
                        confidence, why = "possible", (f"self.{attr} in {container_short}, the "
                                                       "class of the code that writes it")
                    else:
                        confidence, why = "weak", f"{base_name}.{attr} (name only)"
                    counts[confidence] += 1
                    entry = hits.setdefault(symbol.stable_id, {
                        "qname": symbol.qname, "stable_id": symbol.stable_id, "file": file,
                        "role": file_role(file), "modes": set(), "confidence": confidence,
                        "why": why,
                    })
                    entry["modes"].add(mode)
                    if RANK[confidence] < RANK[entry["confidence"]]:
                        entry["confidence"], entry["why"] = confidence, why
        ordered = sorted(hits.values(), key=lambda h: (RANK[h["confidence"]], h["qname"]))
        for entry in ordered:
            entry["modes"] = sorted(entry["modes"])
        if "changes" in slot and owner:
            written_elsewhere = any("writes" in h["modes"] and h["confidence"] != "weak"
                                    for h in ordered)
            slot["exists_in_base"] = written_elsewhere or any(
                c.get("previously_written_here") for c in slot["changes"])
        elif "changes" in slot and self_writers:
            # `clone.combined_queries = ...`: the owner is unknown, but unchanged
            # base code already writes `self.combined_queries` -- the attribute
            # exists; it is not new state.  Owner stays unresolved (name-based).
            slot["exists_in_base"] = True
            slot["owner_by_name"] = sorted(self_writers)
        slot["users"] = {
            "status": "searched",
            "modes_counted": sorted(relevant),
            "mentions_by_confidence": counts,
            "definitions_by_confidence": {
                c: sum(1 for h in ordered if h["confidence"] == c) for c in RANK},
            "mentions_within_edited_code": within_edited,
            "hits": ordered[:MAX_HITS_PER_SLOT],
            "truncated": len(ordered) > MAX_HITS_PER_SLOT,
        }
    return slots


def attribute_surfaces(footprint: dict, contracts: list[dict]) -> list[dict]:
    """Attributes whose MEANING an edit changed without any call edge:
    an edited property (users write `obj.query = x` / read `obj.query`) or a
    changed class-level setting (`option_spec`).  Shaped like slots, so
    `slot_users` can find the code that uses them."""
    out: dict[tuple, dict] = {}
    for site in footprint["sites"]:
        if site["kind"] != "definition" or not site["behavioural"]:
            continue
        role = site.get("definition_role") or ""
        placement = site["placement"]
        if role.startswith("property_") and placement["container_kind"] == "class":
            name = site["qname"].rsplit(".", 1)[-1]
            key = (placement["container"], name)
            entry = out.setdefault(key, {
                "slot": f"{placement['container'].rsplit('.', 1)[-1]}.{name}",
                "owner": placement["container"], "attribute": name,
                "owner_confidence": "definite", "writer_classes": [placement["container"]],
                "reasons": set(), "sites": set(), "relevant_modes": set()})
            entry["reasons"].add(f"property {role.split('_', 1)[1]} edited")
            entry["sites"].add(site["id"])
            # `x.query = v` runs the setter, `x.query` the getter (and a deleter
            # is reached by `del x.query`, counted with writes).
            entry["relevant_modes"].add("reads" if role == "property_getter" else "writes")
    for change in contracts:
        if not change["kind"].startswith("class_attribute_") or not change.get("site"):
            continue
        owner = change["symbol"]
        key = (owner, change["attribute"])
        entry = out.setdefault(key, {
            "slot": f"{owner.rsplit('.', 1)[-1]}.{change['attribute']}",
            "owner": owner, "attribute": change["attribute"], "owner_confidence": "definite",
            "writer_classes": [owner], "reasons": set(), "sites": set(),
            "relevant_modes": set()})
        entry["reasons"].add("class-level setting changed")
        entry["relevant_modes"] |= {"reads", "writes"}
        entry["sites"].add(change["site"])
    result = []
    for key in sorted(out):
        entry = out[key]
        entry["reasons"] = sorted(entry["reasons"])
        entry["sites"] = sorted(entry["sites"])
        entry["relevant_modes"] = sorted(entry["relevant_modes"])
        result.append(entry)
    return result
