"""Stage B (B0) for a batch: patch prep -> LLM #1 behaviors -> LLM #2 judgments -> R(P).

    python experiment-3/stage_b/run_pipeline.py --batch 00
    python experiment-3/stage_b/run_pipeline.py --batch 00 --judge-model anthropic/claude-opus-5.5 --save-as judge-opus
--behaviors-model / --judge-model override config/stage_b.yaml; --save-as NAME writes the
behaviors, judgments and risk to outputs/stage_b/<id>/dev_versions/*_NAME.json (patch prep is
deterministic and always written to the main file).
Needs Stage A finished for the instance (stage_a_output.json).
"""

from __future__ import annotations

import argparse

import calculate_risk
import infer_patch_behaviors
import judge_hypotheses_direct
import prepare_patch
from common_b import b_dir, batch_ids, load_config, stage_a_dir, write_json


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--force", action="store_true", help="ignore the LLM cache")
    parser.add_argument("--behaviors-model", help="override LLM #1's model")
    parser.add_argument("--judge-model", help="override LLM #2's model")
    parser.add_argument("--save-as", help="write LLM outputs and risk to dev_versions/*_NAME.json")
    args = parser.parse_args()
    top = load_config("stage_b")
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        if not (stage_a_dir(iid) / "stage_a_output.json").exists():
            print(f"{iid}: Stage A not finished (no stage_a_output.json); skipped")
            continue
        write_json(b_dir(iid) / "patch_static_context.json", prepare_patch.prepare(iid, top))
        b1 = infer_patch_behaviors.run_one(iid, top, args.force, save_as=args.save_as,
                                           model=args.behaviors_model)
        b2 = judge_hypotheses_direct.run_one(iid, top, args.force, save_as=args.save_as,
                                             model=args.judge_model)
        r = calculate_risk.run_one(iid, args.save_as)
        print(f"{iid}\n    behaviors: {b1}\n    judgments: {b2}\n    {r}")


if __name__ == "__main__":
    main()
