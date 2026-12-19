"""Evidence auditor (job 1 only: missed evidence) for the Stage 2 code analysis agent.

Post-hoc, on a finished run folder. Never sees the repository, the agent's own report or any patch.

  1. CODE cuts every tool result the agent saw into candidates:
       - numbered source lines ("path:N| code"), split per function / class (decorators kept with their def),
         at most 60 lines each; the agent's own scripts (/tmp/...) are skipped;
       - diff hunks (e.g. git show output), labelled with their file;
       - program output (run_python / trace_execution): stdout paragraphs (<= 40 lines) and the stderr tail.
     Candidates already covered by recorded evidence (same file lines, or >= 80% of their lines already in
     an item) and duplicates are dropped.
  2. The LLM decides keep / drop for EVERY candidate (prompts/auditor.md), in batches.
  3. Kept candidates become additions: the excerpt is the candidate text itself (copied by code, checked
     with lines_in_order against the tool result), tagged added_by: auditor, ids A1, A2, ...

Writes audit.json (all candidates with decisions, additions, usage) and evidence_audited.json
(agent items + additions). evidence.json is left untouched.

  python -m code_analysis.auditor --instance-id django__django-12663 [--run FOLDER] [--model ...]
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig
from fault_localization.parsing import extract_json
from code_analysis.agent import ROLES, lines_in_order

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent
PROMPT_FILE = PKG / "prompts" / "auditor.md"

NUM_RE = re.compile(r"^(?P<file>[^\s:|]+\.[A-Za-z0-9_]+):(?P<line>\d+)\| ?(?P<code>.*)$")
DEF_RE = re.compile(r"^\s*(async\s+def|def|class)\s+\w")
DECO_RE = re.compile(r"^\s*@")
MAX_SRC_LINES = 30           # 2026-12-11: was 60; key lines got buried in long chunks (6461 E10)
MAX_OUT_LINES = 40
MAX_GROUP_LINES = 80
COVER_FRACTION = 0.8
CATEGORIES = ("failing_path", "other_implementation", "caller_or_consumer", "regression_commit", "runtime_result",
              "expected_behavior", "context")
TEST_PATH_RE = re.compile(r"(^|/)(tests?|testing)/|(^|/)test_[^/]*\.py$|_tests?\.py$")


# ---------------------------------------------------------------- reading a run
def load_prompt():
    text = PROMPT_FILE.read_text(encoding="utf-8")
    version = re.search(r"prompt_version:\s*(\S+)", text).group(1)
    system = text.split("=== SYSTEM ===", 1)[1].split("=== USER ===", 1)[0].strip()
    user = text.split("=== USER ===", 1)[1].strip()
    return version, system, user, hashlib.sha256(text.encode("utf-8")).hexdigest()


def tool_results(messages) -> Dict[str, tuple]:
    """C-id -> (tool name, args, text the agent saw)."""
    calls = {}
    for m in messages:
        for tc in m.get("tool_calls") or []:
            f = tc.get("function", tc)
            calls[tc["id"]] = (f.get("name"), f.get("arguments"))
    out = {}
    for m in messages:
        if m.get("role") != "tool":
            continue
        c = m.get("content") or ""
        mm = re.match(r"\[(C\d+)\]\n", c)
        if mm:
            name, args = calls.get(m.get("tool_call_id"), (None, None))
            out[mm.group(1)] = (name, args, c[mm.end():])
    return out


# ---------------------------------------------------------------- candidates
def _cand(rid, tool, kind, label, lines, file=None, nums=None):
    return {"result_id": rid, "tool": tool, "kind": kind, "label": label, "text": "\n".join(lines),
            "file": file, "line_numbers": nums or []}


def _split_source(rid, tool, block):
    """block: list of (file, n, code, raw_line), contiguous in one file -> chunks split at def/class
    (decorator lines stay with the def that follows them), at most MAX_SRC_LINES each."""
    chunks, cur = [], []
    for item in block:
        code = item[2]
        prev_deco = bool(cur) and bool(DECO_RE.match(cur[-1][2]))
        if cur and not prev_deco and (DECO_RE.match(code) or DEF_RE.match(code)):
            chunks.append(cur)
            cur = []
        cur.append(item)
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks:
        for k in range(0, len(ch), MAX_SRC_LINES):
            part = ch[k:k + MAX_SRC_LINES]
            if sum(1 for x in part if x[2].strip()) < 2:
                continue
            f, a, b = part[0][0], part[0][1], part[-1][1]
            name = next((re.sub(r"\(.*", "", x[2].strip()) for x in part if DEF_RE.match(x[2])), "")
            out.append(_cand(rid, tool, "source", f"{f}:{a}-{b}" + (f" ({name})" if name else ""),
                             [x[3] for x in part], f, [x[1] for x in part]))
    return out


def candidates_from_result(rid, tool, text) -> List[dict]:
    lines = text.splitlines()
    used = [False] * len(lines)
    cands = []

    # 1. diff hunks
    cur_file, i = None, 0
    while i < len(lines):
        l = lines[i]
        if l.startswith("+++ "):
            cur_file = l[4:].strip()
            cur_file = cur_file[2:] if cur_file.startswith(("a/", "b/")) else cur_file
        if l.startswith("@@"):
            j = i + 1
            while j < len(lines) and lines[j][:1] in ("+", "-", " ", "\\") and not lines[j].startswith(("+++ ", "--- ")):
                j += 1
            hunk = lines[i:j]
            for k in range(i, j):
                used[k] = True
            for k in range(0, len(hunk), MAX_SRC_LINES):
                part = hunk[k:k + MAX_SRC_LINES]
                if sum(1 for x in part if x[1:].strip()) >= 2:
                    cands.append(_cand(rid, tool, "diff", f"diff of {cur_file or '?'} ({part[0][:60]})", part, cur_file))
            i = j
            continue
        i += 1

    # 2. numbered source lines, contiguous per file
    block = []
    def flush():
        if block:
            cands.extend(_split_source(rid, tool, list(block)))
            block.clear()
    for idx, l in enumerate(lines):
        m = NUM_RE.match(l)
        if used[idx] or not m or m.group("file").startswith("/tmp/"):
            if m and m.group("file").startswith("/tmp/"):
                used[idx] = True
            flush()
            continue
        f, n = m.group("file"), int(m.group("line"))
        if block and (block[-1][0] != f or n != block[-1][1] + 1):
            flush()
        block.append((f, n, m.group("code"), l))
        used[idx] = True
    flush()

    # 3. program output (only for runtime tools): stdout paragraphs, stderr tail
    if tool in ("run_python", "trace_execution"):
        rest = [l for k, l in enumerate(lines) if not used[k]]
        txt = "\n".join(rest)
        if tool == "run_python" and "--- stdout ---" in txt:
            head, _, body = txt.partition("--- stdout ---\n")
            stdout, _, stderr = body.partition("--- stderr ---")
        else:
            stdout, stderr = txt, ""
        paras, cur = [], []
        for l in stdout.splitlines():
            if not l.strip():
                if cur:
                    paras.append(cur)
                    cur = []
            else:
                cur.append(l)
        if cur:
            paras.append(cur)
        merged, acc = [], []
        for p in paras:                      # merge small paragraphs so a candidate has some substance
            if acc and len(acc) + len(p) > MAX_OUT_LINES:
                merged.append(acc)
                acc = []
            acc = acc + p
            if len(acc) >= 3:
                merged.append(acc)
                acc = []
        if acc:
            merged.append(acc)
        for p in merged:
            for k in range(0, len(p), MAX_OUT_LINES):
                part = p[k:k + MAX_OUT_LINES]
                cands.append(_cand(rid, tool, "output", f"output of {tool}", part))
        err = [l for l in stderr.strip("\n").splitlines() if l.strip()]
        if err:
            cands.append(_cand(rid, tool, "stderr", f"stderr of {tool}", err[-MAX_OUT_LINES:]))
    return cands


def _strip(l: str) -> str:
    m = NUM_RE.match(l)
    return (m.group("code") if m else l).rstrip()


def _norm_set(text: str) -> set:
    return {s for s in (_strip(l) for l in text.splitlines()) if len(s.strip()) >= 8}


def evidence_index(evidence):
    file_lines, text_lines = set(), set()
    for e in evidence:
        if e.get("file") and e.get("start_line"):
            for n in range(int(e["start_line"]), int(e["end_line"]) + 1):
                file_lines.add((e["file"], n))
        text_lines |= _norm_set(str(e.get("content", "")))
    return file_lines, text_lines


def is_covered(c, idx) -> bool:
    file_lines, text_lines = idx
    if c["kind"] == "source" and c["line_numbers"]:
        n_cov = sum(1 for n in c["line_numbers"] if (c["file"], n) in file_lines)
        if n_cov >= COVER_FRACTION * len(c["line_numbers"]):
            return True
    s = _norm_set(c["text"])
    return bool(s) and len(s & text_lines) >= COVER_FRACTION * len(s)


def _merge(a, b):
    return {**a, "label": f"{a['label']} + {b['label']}", "text": a["text"] + "\n" + b["text"],
            "line_numbers": a["line_numbers"] + b["line_numbers"]}


def group_candidates(cands: List[dict]) -> List[dict]:
    """Within one tool result: adjacent test functions of the same file become one candidate, and diff
    hunks of the same file become one candidate (both up to MAX_GROUP_LINES). The text stays an exact,
    in-order excerpt of that result."""
    out = []
    for c in cands:
        p = out[-1] if out else None
        if p and p["result_id"] == c["result_id"] and p["file"] and p["file"] == c["file"] and \
                len(p["text"].splitlines()) + len(c["text"].splitlines()) <= MAX_GROUP_LINES:
            if c["kind"] == "diff" and p["kind"] == "diff":
                out[-1] = _merge(p, c)
                continue
            if c["kind"] == p["kind"] == "source" and TEST_PATH_RE.search(c["file"]) and \
                    p["line_numbers"] and c["line_numbers"] and 0 < c["line_numbers"][0] - p["line_numbers"][-1] <= 3:
                out[-1] = _merge(p, c)
                continue
        out.append(c)
    return out


def build_candidates(results, evidence) -> List[dict]:
    """Candidates not covered by recorded evidence, and not (>= 80%) repeating an earlier candidate: the same
    code is often seen several times (two reads of one docstring cut a line apart, a search hit inside a
    function read in full); the first occurrence is kept."""
    idx = evidence_index(evidence)
    seen_file_lines, seen_text = set(), set()
    out = []
    for rid, (tool, args, text) in results.items():
        for c in group_candidates(candidates_from_result(rid, tool, text)):
            if is_covered(c, idx) or is_covered(c, (seen_file_lines, seen_text)):
                continue
            seen_file_lines |= {(c["file"], n) for n in c["line_numbers"]} if c["file"] else set()
            seen_text |= _norm_set(c["text"])
            out.append(c)
    for k, c in enumerate(out, 1):
        c["id"] = f"K{k}"
    return out


# ---------------------------------------------------------------- prompt pieces
def render_evidence(evidence):
    parts = []
    for e in evidence:
        loc = (f"excerpt of {e['result_id']} ({e.get('tool')})" if e.get("result_id")
               else f"{e.get('file')}:{e.get('start_line')}-{e.get('end_line')}")
        parts.append(f"{e['id']} [{e['role']}] {loc}: {e.get('note', '')}")
    return "\n".join(parts) or "(none)"


def render_candidates(cands):
    return "\n\n".join(f"{c['id']} [from {c['result_id']} {c['tool']}] {c['label']}\n{c['text']}" for c in cands)


def batches(cands, max_chars):
    out, cur, size = [], [], 0
    for c in cands:
        n = len(c["text"]) + 120
        if cur and size + n > max_chars:
            out.append(cur)
            cur, size = [], 0
        cur.append(c)
        size += n
    if cur:
        out.append(cur)
    return out


def judge(client, rc, system, template, sha, issue, evidence, cands, max_chars, attempts) -> Dict[str, dict]:
    decisions, errors = {}, []
    todo = list(cands)
    for round_ in range(2):                        # second round: only candidates left without a decision
        for b in batches(todo, max_chars):
            user = (template.replace("{ISSUE}", issue).replace("{EVIDENCE}", render_evidence(evidence))
                    .replace("{CANDIDATES}", render_candidates(b)))
            for _ in range(attempts):
                try:
                    resp = client.chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                       rc, role="auditor", prompt_hash=sha, json_mode=True,
                                       variant=f"r{round_}")
                    raw = extract_json(resp.text)
                    ids = {c["id"] for c in b}
                    for d in (raw.get("decisions") or []) if isinstance(raw, dict) else []:
                        if isinstance(d, dict) and d.get("id") in ids and isinstance(d.get("keep"), bool):
                            decisions[d["id"]] = d
                    break
                except (LLMError, ValueError) as e:
                    errors.append(str(e)[:2000])
        todo = [c for c in cands if c["id"] not in decisions]
        if not todo:
            break
    return decisions, errors


# ---------------------------------------------------------------- main
def audit(rdir: Path, inst: dict, cfg: dict, model: Optional[str] = None, evidence_override=None,
          client=None) -> dict:
    messages = json.loads((rdir / "transcript.json").read_text(encoding="utf-8"))["messages"]
    evidence = evidence_override if evidence_override is not None else \
        json.loads((rdir / "evidence.json").read_text(encoding="utf-8"))["evidence"]
    results = tool_results(messages)
    cands = build_candidates(results, evidence)
    version, system, template, sha = load_prompt()
    mcfg = dict(cfg["auditor"])
    if model:
        mcfg["model"] = model
    rc = RoleConfig(**mcfg)
    client = client or OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    decisions, errors = judge(client, rc, system, template, sha, inst["problem_statement"], evidence, cands,
                              int(cfg.get("auditor_batch_chars", 60000)), int(cfg.get("auditor_attempts", 2)))
    additions = []
    for c in cands:
        d = decisions.get(c["id"])
        c["decision"] = d
        if not d or not d["keep"]:
            continue
        role = d.get("role") if d.get("role") in ROLES else "diagnostic"
        if not lines_in_order(c["text"], results[c["result_id"]][2]):      # cannot happen; checked anyway
            continue
        additions.append({"id": f"A{len(additions) + 1}", "kind": "tool_result", "role": role,
                          "result_id": c["result_id"], "tool": c["tool"], "tool_args": results[c["result_id"]][1],
                          "content": c["text"], "note": str(d.get("why", "")), "candidate": c["id"],
                          "category": d.get("category") if d.get("category") in CATEGORIES else None,
                          # importance is set by code from the category (judge picks the category only)
                          "importance": "medium" if d.get("category") in ("context", None) or
                                        d.get("category") not in CATEGORIES else "high",
                          "file": c["file"], "line_numbers": c["line_numbers"],
                          "label": c["label"], "added_by": "auditor"})
    t = client.totals
    return {"prompt_version": version, "prompt_sha256": sha, "model": mcfg, "errors": errors,
            "results_seen": len(results), "evidence_items": len(evidence), "candidates": cands,
            "undecided": [c["id"] for c in cands if not c.get("decision")], "additions": additions,
            "llm_totals": {k: v for k, v in t.__dict__.items()}}


def load_cfg(path=None):
    return yaml.safe_load(Path(path or PKG / "config" / "default.yaml").read_text(encoding="utf-8"))


def load_inst(cfg, iid):
    with open(ROOT / cfg["paths"]["dataset"], encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            if d["instance_id"] == iid:
                return d
    sys.exit(f"{iid} not in the dataset")


def run_dir(cfg, iid, run=None) -> Path:
    base = ROOT / cfg["paths"]["out"] / iid
    return base / (run or (base / "latest.txt").read_text(encoding="utf-8").strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--run")
    ap.add_argument("--config")
    ap.add_argument("--model")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    rdir = run_dir(cfg, a.instance_id, a.run)
    inst = load_inst(cfg, a.instance_id)
    res = audit(rdir, inst, cfg, a.model)
    evidence = json.loads((rdir / "evidence.json").read_text(encoding="utf-8"))["evidence"]
    (rdir / "audit.json").write_text(json.dumps({"instance_id": a.instance_id, "run": rdir.name, **res},
                                                indent=2, default=str), encoding="utf-8")
    high = [x for x in res["additions"] if x.get("importance") == "high"]
    # option A for now (owner, 2026-12-11): ALL kept additions go in; importance is recorded on each item
    (rdir / "evidence_audited.json").write_text(json.dumps(
        {"instance_id": a.instance_id, "note": "agent evidence + all auditor additions (each has category and "
         "importance; filter on importance == 'high' if needed)", "evidence": evidence + res["additions"]},
        indent=2), encoding="utf-8")
    t = res["llm_totals"]
    print(f"{a.instance_id} [{rdir.name}]: {len(res['candidates'])} candidates, {len(res['additions'])} kept "
          f"({len(high)} high; all kept -> evidence_audited.json), "
          f"{len(res['undecided'])} undecided, cost=${t['cost_usd']:.4f}"
          + (f", errors {len(res['errors'])}" if res["errors"] else "") + f" -> {rdir}")


if __name__ == "__main__":
    main()
