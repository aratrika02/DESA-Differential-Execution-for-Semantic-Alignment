"""Experiment 3b, Stage B Steps 0 and 1 (prepare patch, LLM #1 behaviors) for the 17 new instances.

    python experiment-3b/stage_b_steps.py copy-exp3          # the 31: copy Experiment 3's B0/B1 outputs (no LLM)
    python experiment-3b/stage_b_steps.py prepare --batch 07 # B0 for the 17 (no LLM)
    python experiment-3b/stage_b_steps.py behaviors --batch 07   # B1 for the 17 (DeepSeek, one call each)

Runs experiment-3/stage_b/prepare_patch.py and infer_patch_behaviors.py unchanged (frozen behaviors-v1, DeepSeek
V4.1 Flash, experiment-3/config/stage_b.yaml), with 3b's folders: Stage A files from experiment-3b/outputs/stage_a/,
Stage B files to experiment-3b/outputs/stage_b/. Candidate patches for the 17 come from
experiment-3b/ground_truth_labelling/candidate_patches/<id>/patch.diff (PatchDiff's copy of the same OpenHands run;
the local OpenHands logs/ folder does not have them). Scratch-file removal and code extraction are Experiment 3's.
B0/B1 do not use hypotheses, so the 31 Experiment 3 instances reuse Experiment 3's files (copied unchanged).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

EXP3B = Path(__file__).resolve().parent
ROOT = EXP3B.parent
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_b"))
sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))
import common  # noqa: E402
import common_b  # noqa: E402

common.OUT_A = EXP3B / "outputs" / "stage_a"
common_b.OUT_B = EXP3B / "outputs" / "stage_b"
import prepare_patch  # noqa: E402
import infer_patch_behaviors  # noqa: E402

BATCHES = EXP3B / "exp_population" / "batches"
OLD = {f"{b:02d}" for b in range(7)}
PATCHES = "experiment-3b/ground_truth_labelling/candidate_patches/{instance_id}/patch.diff"


def ids_for(batches):
    return [i for b in batches for i in (BATCHES / f"batch_{b}.txt").read_text().split()]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["copy-exp3", "prepare", "behaviors"])
    p.add_argument("--batch", nargs="+", default=["07", "08", "09", "10"])
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    if args.step == "copy-exp3":
        for iid in ids_for(sorted(OLD)):
            src, dst = ROOT / "experiment-3" / "outputs" / "stage_b" / iid, common_b.b_dir(iid)
            for f in ("patch_static_context.json", "patch_behaviors.json"):
                if not (dst / f).exists():
                    shutil.copyfile(src / f, dst / f)
            (dst / "COPIED_FROM_EXPERIMENT_3.txt").write_text(
                f"patch_static_context.json and patch_behaviors.json are copies of experiment-3/outputs/stage_b/{iid}/ "
                "(B0/B1 do not use hypotheses; reused, not rerun).\n")
            print(f"{iid}: copied")
        return
    if set(args.batch) & OLD:
        raise SystemExit("batches 00-06 reuse Experiment 3's B0/B1 outputs (use copy-exp3)")
    top = common.load_config("stage_b")
    top["patch_source"] = PATCHES
    top["patch_fallback"] = PATCHES
    for iid in ids_for(args.batch):
        if args.step == "prepare":
            rec = prepare_patch.prepare(iid, top)
            common.write_json(common_b.b_dir(iid) / "patch_static_context.json", rec)
            print(f"{iid}: {rec['apply_status']} ({rec.get('apply_method', '-')}), files {len(rec['modified_files'])}, "
                  f"scratch removed {len(rec['scratch_files_removed'])}, functions {len(rec.get('changed_functions', []))}")
        else:
            print(f"{iid}: {infer_patch_behaviors.run_one(iid, top, args.force)}")


if __name__ == "__main__":
    main()
