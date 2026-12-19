"""Unified-diff helpers for DESA phase 2: which lines a patch changed, and a line map from a patched file back
to the buggy (base) file, so traces of buggy / gold / candidate line up on base line numbers.

  parse(patch)        {file: {"old_path", "new_path", "new_file", "deleted", "old_changed", "old_anchor",
                       "new_changed", "hunks"}}   file = the path in the patched tree (old path for deletions)
  line_map(patch)     {file: {"inside": {new_line: old_line or None}, "regions": [[new_start, delta], ...],
                       "new_file": bool}}  (None = a line the patch added)
  to_base(m, file, n) the base line of patched line n (None = added by the patch); files the patch does not
                      touch map to themselves
"""
import bisect
import re
from typing import Dict, Optional

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse(patch: str) -> Dict[str, dict]:
    files, cur, o, n, last = {}, None, 0, 0, None
    old_path = None
    for line in (patch or "").splitlines():
        if line.startswith("diff --git "):
            cur, old_path = None, None
            continue
        if line.startswith("--- "):
            p = line[4:].strip()
            old_path = None if p == "/dev/null" else (p[2:] if p.startswith("a/") else p)
            continue
        if line.startswith("+++ "):
            p = line[4:].strip()
            new_path = None if p == "/dev/null" else (p[2:] if p.startswith("b/") else p)
            key = new_path or old_path
            cur = files.setdefault(key, {"old_path": old_path, "new_path": new_path, "new_file": old_path is None,
                                         "deleted": new_path is None, "old_changed": [], "old_anchor": [],
                                         "new_changed": [], "hunks": []})
            continue
        m = HUNK.match(line)
        if m and cur is not None:
            o, n = int(m.group(1)), int(m.group(3))
            ol = int(m.group(2)) if m.group(2) is not None else 1
            nl = int(m.group(4)) if m.group(4) is not None else 1
            last = None
            cur["hunks"].append({"old_start": o, "old_len": ol, "new_start": n, "new_len": nl, "map": {}})
            continue
        if cur is None or not cur["hunks"] or not line or line.startswith("\\"):
            continue
        h = cur["hunks"][-1]
        tag = line[0]
        prev, last = last, tag
        if tag == " ":
            h["map"][n] = o
            o, n = o + 1, n + 1
        elif tag == "-":
            cur["old_changed"].append(o)
            o += 1
        elif tag == "+":
            cur["new_changed"].append(n)
            if prev not in ("+", "-"):
                cur["old_anchor"].append(max(o - 1, 1))      # insertion point in the base file (pure addition)
            h["map"][n] = None
            n += 1
    return files


def line_map(patch: Optional[str]) -> Dict[str, dict]:
    out = {}
    for f, d in parse(patch or "").items():
        if d["deleted"]:
            continue
        inside, regions = {}, [[1, 0]]
        for h in d["hunks"]:
            inside.update({int(k): v for k, v in h["map"].items()})
            end_new = h["new_start"] + h["new_len"]
            end_old = h["old_start"] + h["old_len"]
            regions.append([end_new, end_new - end_old])
        out[f] = {"inside": inside, "regions": regions, "new_file": d["new_file"]}
    return out


def to_base(maps: Dict[str, dict], file: str, n: Optional[int]) -> Optional[int]:
    if n is None:
        return None
    m = maps.get(file)
    if not m:
        return n
    if m.get("new_file"):
        return None
    inside = m["inside"]
    if n in inside or str(n) in inside:
        return inside.get(n, inside.get(str(n)))
    starts = [r[0] for r in m["regions"]]
    i = bisect.bisect_right(starts, n) - 1
    return n - m["regions"][max(i, 0)][1]
