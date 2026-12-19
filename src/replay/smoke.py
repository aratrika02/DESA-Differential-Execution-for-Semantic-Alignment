"""Small replay used by the smoke run: DESA verdicts on a few instances and the Exp 4b grader re-run from its cached
answers on the gate's smoke instances. Fails closed: any difference from the saved results is reported as a failure.
"""
from __future__ import annotations

import time

from src.replay import desa, llm_replay


def run(cfg: dict) -> dict:
    s = cfg["replay_smoke"]
    t0 = time.perf_counter()
    d = desa.run(s.get("desa_dev_ids") or [], s.get("desa_heldout_ids") or [])
    recs = d.pop("_records")
    g = llm_replay.replay(s.get("grader_ids") or [])
    verdicts = [{"set": k, "instance_id": r["instance_id"], "y": r["y"], "rule0": r["rules"]["rule0"],
                 "rule1": r["rules"]["rule1"], "llm_label": r["rules"]["llm_label"], "regression": r["regression"]}
                for k, rs in recs.items() for r in rs]
    mism = sum(len(v) for v in d["mismatches_vs_saved"].values())
    ok = mism == 0 and g["identical"] == g["instances"]
    return {"status": "pass" if ok else "fail", "desa_instances": len(verdicts), "desa_mismatches_vs_saved": mism,
            "desa_mismatch_detail": d["mismatches_vs_saved"], "desa_verdicts": verdicts, "grader_replay": g,
            "seconds": round(time.perf_counter() - t0, 2)}
