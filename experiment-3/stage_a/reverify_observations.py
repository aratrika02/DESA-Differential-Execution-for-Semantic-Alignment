"""Re-check reproduction observations with the current rule (lines in order)
from the full command outputs saved in reproduction_transcript.json. No agent
is rerun. Updates reproduction.json and lists instances whose verified set
changed (their retrieval saw a different reproduction report: rerun it).

    python experiment-3/stage_a/reverify_observations.py --all
"""

from __future__ import annotations

import argparse

from common import BATCHES, batch_ids, instance_dir, read_json, write_json
from reproduce_issue import VERIFY_RULE, verify_observations


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--all", action="store_true")
    args = parser.parse_args()
    batches = sorted(p.stem for p in BATCHES.glob("batch_*.txt")) if args.all else [args.batch]
    for b in batches:
        for iid in batch_ids(b):
            d = instance_dir(iid)
            if not (d / "reproduction.json").exists() or not (d / "reproduction_transcript.json").exists():
                continue
            rep = read_json(d / "reproduction.json")
            if rep.get("pipeline_failure"):
                continue
            full = read_json(d / "reproduction_transcript.json")["commands_full"]
            new = verify_observations([{"command_index": o["command_index"], "excerpt": o["excerpt"]}
                                       for o in rep["observations"]], full)
            before = [o["verified"] for o in rep["observations"]]
            after = [o["verified"] for o in new]
            rep["observations"], rep["observation_check"] = new, VERIFY_RULE
            write_json(d / "reproduction.json", rep)
            if before != after:
                print(f"{iid}: verified {sum(before)}/{len(before)} -> {sum(after)}/{len(after)}  "
                      f"-> rerun retrieve_context.py")


if __name__ == "__main__":
    main()
