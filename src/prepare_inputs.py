"""One-time snapshot of the gate's inputs into experiments/inputs/ (run once, output is committed).

    python -m src.prepare_inputs

For each of the 48 Experiment 4b instances, copies six existing files (no LLM calls, nothing recomputed):
    issue.json               <- experiment-3b/outputs/stage_a/<id>/instance.json
    issue_spec.json          <- experiment-4b/outputs/part_a/<id>/issue_spec.json
    patch_behaviors.json     <- experiment-4b/outputs/part_b/<id>/patch_behaviors.json
    reproduction_rerun.json  <- experiment-4b/outputs/part_b/<id>/reproduction_rerun.json
    grades_deepseek.json     <- experiment-4b/outputs/part_b/<id>/dev_versions/grades_deepseek.json
    report.json              <- cache/<submission>/logs/<id>/report.json   (SWE-bench evaluation report)
Writes:
    experiments/inputs/<id>/<file>      working copies read by the gate
    experiments/inputs/store/<sha256>   content-addressed copies used by evidence repair
    experiments/inputs/manifest.json    sha256 of every file, and the snapshot time ("created")
    experiments/inputs/labels.csv       instance_id, y, y_astra (experiment-4b/exp_population/labels.csv, with the
                                        owner's decisions in desa/labels_human.csv applied to y: the report's labels)
"""
from __future__ import annotations

import csv
import shutil
from datetime import datetime, timezone

from src.common import ROOT, ROLES, sha256_file, write_json

SUBMISSION = "20241029_OpenHands-CodeAct-2.1-sonnet-20241022"
OUT = ROOT / "experiments" / "inputs"
SOURCES = {
    "issue": "experiment-3b/outputs/stage_a/{i}/instance.json",
    "spec": "experiment-4b/outputs/part_a/{i}/issue_spec.json",
    "behaviors": "experiment-4b/outputs/part_b/{i}/patch_behaviors.json",
    "rerun": "experiment-4b/outputs/part_b/{i}/reproduction_rerun.json",
    "grades": "experiment-4b/outputs/part_b/{i}/dev_versions/grades_deepseek.json",
    "report": f"cache/{SUBMISSION}/logs/{{i}}/report.json",
}


def main() -> None:
    with open(ROOT / "experiment-4b/exp_population/labels.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(ROOT / "desa/labels_human.csv", encoding="utf-8") as f:
        human = {r["instance_id"]: r["y"] for r in csv.DictReader(f)}
    manifest = {"schema": "sdsl-gate-inputs/0.1",
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "instances": {}}
    (OUT / "store").mkdir(parents=True, exist_ok=True)
    for r in rows:
        iid = r["instance_id"]
        entry = {}
        for role, fname in ROLES.items():
            src = ROOT / SOURCES[role].format(i=iid)
            dst = OUT / iid / fname
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            h = sha256_file(dst)
            shutil.copyfile(dst, OUT / "store" / h)
            entry[role] = {"file": fname, "sha256": h, "source": SOURCES[role].format(i=iid)}
        manifest["instances"][iid] = entry
    write_json(OUT / "manifest.json", manifest)
    with open(OUT / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["instance_id", "y", "y_astra"])
        for r in rows:
            w.writerow([r["instance_id"], human.get(r["instance_id"], r["y"]), r["y"]])
    print(f"{len(rows)} instances, {len(rows) * len(ROLES)} files -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
