"""Priority-based action scheduling (OrcaLoca section 3.2).

Adapted from OrcaLoca's Orcar/types.py (SearchActionStep, SearchActionHistory, SearchQueue) and
SearchWorker._check_action_valid (MIT, (c) 2025 Leo Yu).

- Every action has a priority; default 1 (basic), decomposed actions 2, related-file actions 2.
- A counter per unique action: each time the LLM proposes the same action again its count goes up;
  before popping, the queue is re-sorted and an action's priority becomes max(priority, count).
- Ties pop in insertion order (first in, first out).
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .search_api import search_input_of


@dataclass(frozen=True)
class SearchAction:
    action: str
    args: Tuple[Tuple[str, object], ...]   # sorted (key, value) pairs; None values removed

    @staticmethod
    def make(action: str, args: dict) -> "SearchAction":
        clean = {k: v for k, v in (args or {}).items() if v is not None and v != ""}
        return SearchAction(action, tuple(sorted(clean.items())))

    @property
    def kwargs(self) -> dict:
        return dict(self.args)

    def search_input(self) -> str:
        return search_input_of(self.action, self.kwargs)

    def to_json(self) -> dict:
        return {"action": self.action, "action_input": self.kwargs}

    def __str__(self) -> str:
        return f"{self.action}({', '.join(f'{k}={v!r}' for k, v in self.args)})"


class ActionHistory:
    def __init__(self):
        self.counts: Dict[SearchAction, int] = {}

    def add(self, a: SearchAction) -> None:
        self.counts[a] = self.counts.get(a, 0) + 1

    def count(self, a: SearchAction) -> int:
        return self.counts.get(a, 0)

    def __contains__(self, a: SearchAction) -> bool:
        return a in self.counts

    def keys(self) -> List[SearchAction]:
        return list(self.counts)


class SearchQueue:
    def __init__(self, priority_cfg: dict):
        self.cfg = priority_cfg
        self.heap: List[Tuple[float, int, SearchAction]] = []
        self.order = 0

    def push(self, a: SearchAction, priority: float | None = None) -> None:
        if priority is None or not self.cfg.get("enable", True):
            priority = self.cfg["basic"]
        heapq.heappush(self.heap, (-priority, self.order, a))
        self.order += 1

    def resort(self, history: ActionHistory) -> None:
        new = []
        for neg, order, a in self.heap:
            c = history.count(a)
            if c > -neg:
                neg = -c
            new.append((neg, order, a))
        heapq.heapify(new)
        self.heap = new

    def pop(self) -> SearchAction:
        return heapq.heappop(self.heap)[2]

    def snapshot(self) -> List[dict]:
        return [{"priority": -neg, "action": str(a)} for neg, _, a in sorted(self.heap)]

    def __len__(self) -> int:
        return len(self.heap)


def action_valid(a: SearchAction, history: ActionHistory) -> bool:
    """OrcaLoca _check_action_valid: not seen before, and search_class / search_callable on the
    same name (and same file_path, if given) count as the same search."""
    if a in history:
        return False
    k = a.kwargs
    if a.action == "search_class":
        for h in history.keys():
            hk = h.kwargs
            if h.action != "search_callable" or hk.get("query_name") != k.get("class_name"):
                continue
            if "file_path" not in k and "file_path" not in hk:
                return False
            if "file_path" in k and hk.get("file_path") == k["file_path"]:
                return False
    if a.action == "search_callable":
        for h in history.keys():
            hk = h.kwargs
            if h.action != "search_class" or hk.get("class_name") != k.get("query_name"):
                continue
            if "file_path" not in k and "file_path" not in hk:
                return False
            if "file_path" in k and hk.get("file_path") == k["file_path"]:
                return False
    return True
