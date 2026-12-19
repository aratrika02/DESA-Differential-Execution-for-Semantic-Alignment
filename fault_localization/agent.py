"""OrcaLoca-style fault-localization agent (OrcaLoca Algorithm 1).

Adapted from OrcaLoca's Orcar/search_agent.py SearchWorker._run_step (MIT, (c) 2025 Leo Yu).

Each step:
  1. the searcher LLM sees the issue, its own past observations, the pruned search context,
     the newest search result and the queue, and returns an observation, potential bug
     locations (PB) and new search actions;
  2. new actions go into the priority queue (redundant ones are skipped; repeated proposals
     raise the action's count, which raises its priority);
  3. if the queue is empty, or the step cap is reached, the agent concludes;
  4. the queue is re-sorted and the top action is executed (an action whose result was already
     retrieved is skipped and the next one popped);
  5. action decomposition: a class result -> its methods scored by the scorer sub-agent, top-k
     pushed with higher priority; a file result -> its functions (and small classes) scored, top-k
     pushed; a disambiguation result -> the candidate locations pushed (methods scored first);
     plus the file that holds the result, pushed with higher priority;
  6. context pruning: every kept search result gets the mean CodeGraph distance to the current
     PB; the closest top-k (12) form the context shown in the next step.
Conclusion: the LLM names the bug locations from that context. A method that does not exist in
the graph is blanked (as OrcaLoca does). If the answer cannot be read, the top-k context entries
are used instead.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .codegraph import CodeGraph, NO_PATH
from .llm import LLMError, OpenRouterClient, RoleConfig
from .parsing import ParseError, parse_conclusion, parse_explore
from .prompts import PromptFile
from .scheduler import ActionHistory, SearchAction, SearchQueue, action_valid
from .scorer import CodeScorer
from .search_api import SearchManager, tool_descriptions


@dataclass
class SearchResult:
    action: SearchAction
    content: str
    step: int


def _uid_to_loc(uid: str, kg: CodeGraph) -> dict:
    parts = uid.split("::")
    t = kg.ntype(uid)
    if t == "method":
        return {"file_path": parts[0], "class_name": parts[-2], "method_name": parts[-1]}
    if t == "class":
        return {"file_path": parts[0], "class_name": parts[-1], "method_name": ""}
    if t in ("function", "global_variable"):
        return {"file_path": parts[0], "class_name": "", "method_name": parts[-1]}
    return {"file_path": parts[0], "class_name": "", "method_name": ""}


def bug_query(loc: dict) -> Optional[str]:
    """OrcaLoca BugLocations.bug_query."""
    fp, c, m = loc.get("file_path", ""), loc.get("class_name", ""), loc.get("method_name", "")
    if not fp:
        return None
    if c and m:
        return f"{fp}::{c}::{m}"
    if m:
        return f"{fp}::{m}"
    if c:
        return f"{fp}::{c}"
    return fp


class Localizer:
    def __init__(self, *, repo_path: str, problem_statement: str, cfg: dict, client: OpenRouterClient,
                 searcher_rc: RoleConfig, scorer_rc: RoleConfig, hints: Optional[List[dict]] = None,
                 graph: Optional[CodeGraph] = None, log_path: Optional[Path] = None):
        self.cfg = cfg
        s = cfg["search"]
        self.s = s
        self.client = client
        self.searcher_rc = searcher_rc
        self.p = PromptFile("searcher", cfg.get("prompt_lock", {}).get("searcher_sha256"))
        self.ps = PromptFile("scorer", cfg.get("prompt_lock", {}).get("scorer_sha256"))
        t0 = time.time()
        self.kg = graph or CodeGraph(repo_path, cfg.get("exclude") or [])
        self.graph_seconds = round(time.time() - t0, 1)
        self.sm = SearchManager(self.kg)
        self.problem = problem_statement
        self.scorer = CodeScorer(client, scorer_rc, self.ps, problem_statement, s["scorer_parallel"])
        self.queue = SearchQueue(s["priority"])
        self.history = ActionHistory()
        self.hints = hints or []
        self.observations: List[str] = []
        self.current_search: List[SearchResult] = []
        self.search_cache: List[SearchResult] = []
        self.cache_view: List[dict] = []
        self.last_observation = ""
        self.log_path = log_path
        self.log: List[dict] = []
        self.system = self.p.get("SYSTEM", tool_desc=tool_descriptions(),
                                 step_format=self.p.get("STEP_FORMAT"), bug_locations=self.p.get("BUG_OUTPUT"))

    # ------------------------------------------------------------ logging
    def _emit(self, rec: dict) -> None:
        self.log.append(rec)
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, default=str) + "\n")

    # ------------------------------------------------------------ prompt pieces
    def _problem_msg(self) -> str:
        if self.hints:
            names = ", ".join(h["keyword"] for h in self.hints)
            return self.p.get("PROBLEM_WITH_HINTS", problem_statement=self.problem, hint_names=names)
        return self.p.get("PROBLEM", problem_statement=self.problem)

    def _sr(self, section: str, r: SearchResult) -> str:
        return self.p.get(section, search_action=r.action.action,
                          search_action_input=json.dumps(r.action.kwargs), search_content=r.content)

    def _queue_msg(self) -> str:
        items = "\n".join(self.p.get("QUEUE_ITEM", search_action=a.action,
                                     search_action_input=json.dumps(a.kwargs))
                          for _, _, a in sorted(self.queue.heap))
        return self.p.get("QUEUE_STATUS", queue_length=len(self.queue), queue_items=items)

    def _format_msg(self, step_type: str) -> str:
        fmt = self.p.get("BUG_OUTPUT") if step_type == "CONCLUSION" else self.p.get("STEP_FORMAT")
        return self.p.get("FORMAT_CONTROL", step_type=step_type, output_format=fmt)

    def _messages(self, kind: str, new_info: str = "") -> List[dict]:
        """Message order as in OrcaLoca SearchChatFormatter.format:
        system, current instruction, issue, past observations, pruned context, queue, format."""
        msgs = [{"role": "system", "content": self.system}]
        if kind == "explore":
            msgs.append({"role": "user", "content": self.p.get("EXPLORE_INSTRUCTION", new_info=new_info)})
        elif kind == "conclusion":
            msgs.append({"role": "user", "content": self.p.get("CONCLUSION_INSTRUCTION")})
        msgs.append({"role": "user", "content": self._problem_msg()})
        msgs += [{"role": "assistant", "content": o} for o in self.observations]
        if kind == "first":
            msgs.append({"role": "user", "content": self._format_msg("REGULAR")})
            return msgs
        msgs += [{"role": "assistant", "content": self._sr("SEARCH_RESULT", r)} for r in self.search_cache]
        if kind == "explore":
            msgs.append({"role": "assistant", "content": self._queue_msg()})
            msgs.append({"role": "user", "content": self._format_msg("REGULAR")})
        else:
            msgs.append({"role": "user", "content": self._format_msg("CONCLUSION")})
        return msgs

    # ------------------------------------------------------------ LLM with JSON repair
    def _ask(self, msgs: List[dict], parse, step: int, kind: str):
        attempts = []
        convo = list(msgs)
        for j in range(self.s["json_retries"] + 1):
            resp = None
            for a in range(self.s["llm_attempts"]):
                try:
                    resp = self.client.chat(convo, self.searcher_rc, role="searcher",
                                            prompt_hash=self.p.sha256, json_mode=True)
                    break
                except LLMError as e:
                    attempts.append({"llm_error": str(e)[:500]})
            if resp is None:
                return None, attempts
            rec = {"cached": resp.cached, "cache_key": resp.cache_key, "seconds": resp.seconds,
                   "usage": resp.usage, "served_model": resp.served_model,
                   "served_provider": resp.served_provider, "text": resp.text}
            try:
                parsed = parse(resp.text)
                attempts.append(rec)
                return parsed, attempts
            except ParseError as e:
                rec["parse_error"] = str(e)
                attempts.append(rec)
                convo = convo + [{"role": "assistant", "content": resp.text},
                                 {"role": "user", "content": self.p.get("JSON_REPAIR", error=str(e))}]
        return None, attempts

    # ------------------------------------------------------------ heuristics
    def _frame(self, r: SearchResult):
        return self.sm.frame(r.action.action, r.action.search_input())

    def _query(self, r: SearchResult) -> Optional[str]:
        f = self._frame(r)
        return f.search_query if f else None

    def _valid_search(self, r: SearchResult) -> bool:
        f = self._frame(r)
        if f is None or f.query_type in ("disambiguation", "file") or f.is_skeleton:
            return False
        return self.kg.exists(f.search_query)

    def _heuristic(self, r: SearchResult, pb_maps: Dict[str, Dict[str, int]]) -> float:
        if not self._valid_search(r):
            return -1
        if not pb_maps:
            return 0
        q = self._query(r)
        return sum(m.get(q, NO_PATH) for m in pb_maps.values()) / len(pb_maps)

    def _pb_maps(self, pbs: List[dict]) -> Dict[str, Dict[str, int]]:
        maps = {}
        for pb in pbs:
            q = bug_query(pb)
            if q is not None and self.kg.exists(q) and q not in maps:
                maps[q] = self.kg.hops_from(q)
        return maps

    def _prune(self, pbs: List[dict]) -> None:
        maps = self._pb_maps(pbs)
        scored, seen = [], set()
        for i, r in enumerate(self.current_search):
            q = self._query(r)
            if q in seen:
                continue
            seen.add(q)
            scored.append((self._heuristic(r, maps), i, r))
        scored.sort(key=lambda x: (x[0], x[1]))
        top = scored[: self.s["top_k_search"]]
        self.search_cache = [r for _, _, r in top]
        self.cache_view = [{"uid": self._query(r), "heuristic": h} for h, _, r in top]

    # ------------------------------------------------------------ queue processing
    def _push(self, a: SearchAction, priority: Optional[float]) -> bool:
        if action_valid(a, self.history):
            self.queue.push(a, priority)
            self.history.add(a)
            return True
        return False

    def _execute_next(self) -> List[tuple]:
        results, skipped = [], []
        while self.queue and len(results) < self.s["batch_size"]:
            a = self.queue.pop()
            content = self.sm.call(a.action, a.kwargs)
            r = SearchResult(a, content, len(self.log))
            if self.s["redundancy_control"]:
                q = self._query(r)
                if q is not None and self.sm.check_and_add_query(q):
                    skipped.append(str(a))
                    continue
            results.append(r)
        return results, skipped

    def _rank(self, names: List[str], codes: List[str], top_k: int, quirk: bool = False):
        scores = self.scorer.score(codes) if codes else []
        rows = [{"uid": n, **s} for n, s in zip(names, scores)]
        kept = sorted((x for x in rows if x["score"] > self.s["score_threshold"]),
                      key=lambda x: x["score"], reverse=True)
        k = top_k
        if quirk and len(kept) <= top_k:
            k = 1        # OrcaLoca disambiguation ranking keeps only the best one when <= top_k pass
        return kept[:k], rows

    def _decompose(self, r: SearchResult) -> dict:
        f = self._frame(r)
        rec = {"result_of": str(r.action), "pushed": [], "scored": []}
        if f is None:
            return rec
        P = self.s["priority"]
        sd = self.s["score_decomposition"]
        pushed: List[SearchAction] = []
        if sd["class"] and f.query_type == "class":
            names, codes = self.sm.class_methods(f.search_query)
            top, rows = self._rank(names, codes, self.s["top_k_methods"])
            rec["scored"] += rows
            for x in top:
                p = x["uid"].split("::")
                pushed.append(SearchAction.make("search_method_in_class", {
                    "class_name": p[-2], "method_name": p[-1], "file_path": f.file_path}))
        if sd["file"] and f.query_type == "file":
            names, codes = self.sm.file_functions(f.search_query)
            top, rows = self._rank(names, codes, self.s["top_k_functions"])
            rec["scored"] += rows
            for x in top:
                p = x["uid"].split("::")
                pushed.append(SearchAction.make("search_callable", {"query_name": p[-1], "file_path": p[0]}))
        if sd["disambiguation"] and f.query_type == "disambiguation":
            k = r.action.kwargs
            if r.action.action == "search_class":
                for fp in self.sm.disambiguous_paths(k["class_name"]):
                    pushed.append(SearchAction.make("search_class", {"class_name": k["class_name"], "file_path": fp}))
            elif r.action.action == "search_file_contents":
                for fp in self.sm.disambiguous_paths(k["file_name"]):
                    pushed.append(SearchAction.make("search_file_contents", {
                        "file_name": k["file_name"], "directory_path": os.path.dirname(fp) or "."}))
            else:
                if r.action.action == "search_method_in_class":
                    names, codes = self.sm.disambiguous_methods(k["method_name"], class_name=k["class_name"])
                else:
                    names, codes = self.sm.disambiguous_methods(k["query_name"], file_path=k.get("file_path"))
                top, rows = self._rank(names, codes, self.s["top_k_disambiguation"], quirk=True)
                rec["scored"] += rows
                for x in top:
                    p = x["uid"].split("::")
                    if len(p) == 3:
                        pushed.append(SearchAction.make("search_method_in_class", {
                            "class_name": p[1], "method_name": p[2], "file_path": p[0]}))
                    else:
                        pushed.append(SearchAction.make("search_callable", {"query_name": p[-1], "file_path": p[0]}))
        for a in pushed:
            if self._push(a, P["decomposition"]):
                rec["pushed"].append(str(a))
        # related file (OrcaLoca: the file holding the result, priority related_file)
        if f.file_path and self.kg.ntype(os.path.normpath(f.file_path)) == "file":
            fa = SearchAction.make("search_file_contents", {
                "file_name": os.path.basename(f.file_path),
                "directory_path": os.path.dirname(f.file_path) or "."})
            if self._push(fa, P["related_file"]):
                rec["pushed"].append(str(fa) + " [related file]")
        return rec

    # ------------------------------------------------------------ main loop
    def run(self) -> dict:
        started = time.time()
        for h in self.hints:      # OrcaLoca parse_search_input_step
            if h.get("class_name"):
                a = SearchAction.make("search_method_in_class", {"class_name": h["class_name"],
                                      "method_name": h["keyword"], "file_path": h.get("file_path")})
            else:
                a = SearchAction.make("search_callable", {"query_name": h["keyword"],
                                      "file_path": h.get("file_path")})
            self.queue.push(a)
            self.history.add(a)

        stop_reason, new_info, kind, pbs = None, "", "first", []
        explore_steps = 0
        while True:
            if explore_steps >= self.s["max_steps"]:
                stop_reason = "max_steps"
                break
            msgs = self._messages(kind, new_info)
            parsed, attempts = self._ask(msgs, parse_explore, explore_steps, kind)
            explore_steps += 1
            rec = {"step": explore_steps, "kind": kind, "attempts": attempts}
            if parsed is None:
                rec["error"] = "no usable answer (LLM error or unreadable JSON)"
                obs, pbs_new, actions, dropped = "", pbs, [], []
                if all("llm_error" in x for x in attempts) and attempts:
                    self._emit(rec)
                    stop_reason = "step_failed"      # LLM error on an explore step; conclusion still attempted
                    break
            else:
                obs, pbs_new, actions, dropped = parsed
            pbs = pbs_new
            proposed = []
            for a in actions:
                valid = action_valid(a, self.history)
                if valid:
                    self.queue.push(a)
                self.history.add(a)       # counts repeats (raises priority on resort)
                proposed.append({"action": str(a), "queued": valid, "count": self.history.count(a)})
            if obs:
                self.observations.append(obs)
                self.last_observation = obs
            rec.update({"observation": obs, "potential_bug_locations": pbs, "proposed": proposed,
                        "dropped_actions": dropped})
            if len(self.queue) == 0:
                rec["queue_empty"] = True
                self._emit(rec)
                stop_reason = "queue_empty"
                break
            if self.s["priority"].get("enable", True):
                self.queue.resort(self.history)
            results, skipped = self._execute_next()
            rec["skipped_duplicates"] = skipped
            if not results:
                rec["queue_exhausted_by_duplicates"] = True
                self._emit(rec)
                stop_reason = "queue_empty"
                break
            rec["executed"] = [str(r.action) for r in results]
            rec["decomposition"] = [self._decompose(r) for r in results]
            new_info = ""
            maps = self._pb_maps(pbs)
            for r in results:
                if self._heuristic(r, maps) >= 0:
                    self.current_search.append(r)
                new_info += self._sr("NEW_INFO", r) + "\n"
            if self.s["context_control"]:
                self._prune(pbs)
            else:
                self.search_cache.extend(results)
                self.cache_view = [{"uid": self._query(r), "heuristic": None} for r in self.search_cache]
            rec["context"] = self.cache_view
            rec["queue_after"] = self.queue.snapshot()[:30]
            rec["queue_length"] = len(self.queue)
            self._emit(rec)
            kind = "explore"

        # conclusion
        # The conclusion call is made even after a failed step (e.g. the searcher ran out of tokens):
        # the context gathered so far is still there. Only if it fails too is the context fallback used.
        crec = {"step": "conclusion", "stop_reason": stop_reason}
        bug_locations, source = None, "llm"
        parsed, attempts = self._ask(self._messages("conclusion"), parse_conclusion, -1, "conclusion")
        crec["attempts"] = attempts
        if parsed is not None:
            bug_locations = []
            for b in parsed:
                if b["class_name"] and b["method_name"] and \
                        not self.kg.exists(f"{b['file_path']}::{b['class_name']}::{b['method_name']}"):
                    b = {**b, "method_name": "", "note": "method not in graph; blanked (OrcaLoca rule)"}
                bug_locations.append(b)
        top_k_ctx = [_uid_to_loc(self._query(r), self.kg) for r in self.search_cache[: self.s["top_k_output"]]
                     if self._query(r)]
        if bug_locations is None:
            bug_locations, source = top_k_ctx, "context_fallback"
        crec.update({"bug_locations": bug_locations, "source": source})
        self._emit(crec)
        t = self.client.totals
        scored = [x for r in self.log if isinstance(r.get("step"), int)
                  for d in r.get("decomposition", []) for x in d["scored"]]
        score_counts = {"total": len(scored),
                        "failed": sum(1 for x in scored if x["status"] == "failed"),
                        "unparsed": sum(1 for x in scored if x["status"] == "unparsed")}
        return {
            "scores": score_counts,
            "bug_locations": bug_locations,
            "bug_locations_source": source,
            "top_k_from_context": top_k_ctx,
            "conclusion": self.last_observation,
            "stop_reason": stop_reason,
            "explore_steps": explore_steps,
            "actions_executed": sum(len(r.get("executed", [])) for r in self.log if isinstance(r.get("step"), int)),
            "final_context": self.cache_view,
            "seconds": round(time.time() - started, 1),
            "graph_seconds": self.graph_seconds,
            "graph_stats": self.kg.stats(),
            "llm_totals": {k: v for k, v in t.__dict__.items()},
            "prompt_sha256": {"searcher": self.p.sha256, "scorer": self.ps.sha256},
        }
