"""Extract the agent's stated reasoning from OpenHands trajectories (Experiment 2, Step 2).

Mechanical extraction only: no summarising, interpreting, labelling or judging.

For each instance it reads
    experiment-2/candidate_artifacts/<instance_id>/trajectory.json
and writes
    experiment-2/outputs/reasoning_blocks/<instance_id>.json

Kept:
    - text of every assistant message before the closing summary, verbatim, in order,
      as blocks R001, R002, ... (assistant messages with no text are skipped)
    - the closing summary (final assistant message), verbatim, as FINAL
Excluded:
    system and user messages, tool-call arguments (edits, commands), tool results,
    and anything after the closing summary.

A trajectory is processed only if it is complete:
    - the final assistant message contains text,
    - the final assistant message has no tool call,
    - the final assistant message comes after the final tool result.
Otherwise the output file records the failed checks and contains no reasoning.

Usage (from the SDSL root):
    python experiment-2/reasoning_drift/extract_reasoning.py               # all instances in the batch files
    python experiment-2/reasoning_drift/extract_reasoning.py ID [ID ...]   # specific instances
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]          # experiment-2/
BATCHES = EXP / "exp_population" / "batches"
ARTIFACTS = EXP / "candidate_artifacts"
OUT = EXP / "outputs" / "reasoning_blocks"
PARSER_VERSION = "extract-reasoning-v1"


def message_text(message: dict) -> str:
    """Text of a message, unchanged. Content is a list of parts; only text parts are kept."""
    content = message.get("content")
    if isinstance(content, str):
        return content
    parts = [p.get("text", "") for p in content or [] if isinstance(p, dict) and p.get("type") == "text"]
    return "\n".join(parts)


def completeness_flags(messages: list[dict]) -> list[str]:
    assistant_idx = [i for i, m in enumerate(messages) if m.get("role") == "assistant"]
    if not assistant_idx:
        return ["no assistant message"]
    last = assistant_idx[-1]
    flags = []
    if not message_text(messages[last]).strip():
        flags.append("final assistant message has no text")
    if messages[last].get("tool_calls"):
        flags.append("final assistant message contains a tool call")
    tool_idx = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    if tool_idx and tool_idx[-1] > last:
        flags.append("final assistant message comes before the final tool result")
    return flags


def extract(instance_id: str) -> dict:
    path = ARTIFACTS / instance_id / "trajectory.json"
    raw = path.read_bytes()
    messages = json.loads(raw)
    assistant_idx = [i for i, m in enumerate(messages) if m.get("role") == "assistant"]
    flags = completeness_flags(messages)

    record = {
        "instance_id": instance_id,
        "complete": not flags,
        "flags": flags,
        "reasoning_blocks": [],
        "closing_summary": None,
        "metadata": {
            "parser_version": PARSER_VERSION,
            "source_file": str(path.relative_to(EXP.parent)),
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "source_messages": len(messages),
            "assistant_messages": len(assistant_idx),
            "reasoning_blocks": 0,
            "assistant_messages_without_text": 0,
            "closing_summary_found": False,
        },
    }
    if flags:
        return record

    final_idx = assistant_idx[-1]
    blocks, empty = [], 0
    for turn, i in enumerate(assistant_idx[:-1], start=1):
        text = message_text(messages[i])
        if not text.strip():
            empty += 1
            continue
        blocks.append({"id": f"R{len(blocks) + 1:03d}", "assistant_turn": turn,
                       "message_index": i, "text": text})

    record["reasoning_blocks"] = blocks
    record["closing_summary"] = {"id": "FINAL", "assistant_turn": len(assistant_idx),
                                 "message_index": final_idx,
                                 "text": message_text(messages[final_idx])}
    record["metadata"].update(reasoning_blocks=len(blocks),
                              assistant_messages_without_text=empty,
                              closing_summary_found=True)
    return record


def batch_ids() -> list[str]:
    ids = []
    for path in sorted(BATCHES.glob("batch_*.txt")):
        ids += [line.strip() for line in path.open() if line.strip()]
    return ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("instance_id", nargs="*", help="default: every instance in the batch files")
    args = parser.parse_args()

    ids = args.instance_id or batch_ids()
    OUT.mkdir(parents=True, exist_ok=True)
    flagged = []
    for iid in ids:
        record = extract(iid)
        (OUT / f"{iid}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
        meta = record["metadata"]
        if record["complete"]:
            print(f"{iid:28}  {meta['reasoning_blocks']:3d} blocks + FINAL  "
                  f"({meta['assistant_messages']} assistant messages, "
                  f"{meta['assistant_messages_without_text']} without text)")
        else:
            flagged.append(iid)
            print(f"{iid:28}  FLAGGED: {'; '.join(record['flags'])}")
    print(f"wrote {len(ids)} file(s) -> {OUT}")
    if flagged:
        print(f"!! {len(flagged)} flagged as incomplete: {', '.join(flagged)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
