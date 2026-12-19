"""Replay of the text-based intent experiments (report Sections 3.3-3.4, 4.1-4.2): Exp 3b (hypotheses), Exp 4b / 4c / 4d
(specification, spec writer changed), the Opus-vs-DeepSeek grader check on the shared 31, the grader-noise reruns,
the spec-damage conditions and the gold-patch check (Exp 4g).

Everything is recomputed from per-instance files:
  Exp 3b  posteriors p_i(1) from the priors and the evidence-score matrix (lambda 0.15, experiment-3's
          update_probabilities), then R_H = sum_i p_i(1) (1 - q_i) from the saved hypothesis judgments
          (experiment-3's calculate_risk). Checked against the saved posteriors, the saved risk and risk_summary.csv.
  Exp 4x  R_S = max(p_violated of every POST / INV item, p_unrequested_harm of every uncovered behaviour) from the
          saved grades. Checked against the stored scores.main of each grades file.
"""
from __future__ import annotations

import statistics
import sys
from collections import Counter

from src.replay.common import ROOT, at_threshold, auroc, batch_ids, labels, path, read_csv, read_json

THRESHOLD = 0.5
B4 = "experiment-4b/exp_population/batches"


def dev_ids() -> list[str]:
    return batch_ids(B4, 0, 10)


def shared31() -> list[str]:
    return batch_ids(B4, 0, 6)


# ---------------- Exp 3b ----------------

def _exp3_funcs():
    sys.path.insert(0, str(ROOT / "experiment-3" / "stage_a"))
    sys.path.insert(0, str(ROOT / "experiment-3" / "stage_b"))
    from update_probabilities import update_probabilities  # experiment-3, unchanged
    from calculate_risk import calculate_risk  # experiment-3, unchanged
    return update_probabilities, calculate_risk


def exp3b_scores() -> dict:
    update_probabilities, calculate_risk = _exp3_funcs()
    summary = {r["instance_id"]: r for r in read_csv("experiment-3b/outputs/risk_summary.csv")}
    out, problems = {}, []
    for iid in dev_ids():
        a = f"experiment-3b/outputs/stage_a/{iid}"
        sa = read_json(f"{a}/stage_a_output.json")
        ev = read_json(f"{a}/evidence_scores.json")
        hyps = sa["hypotheses"]
        if [h["id"] for h in hyps] != ev["hypothesis_ids"]:
            problems.append(f"{iid}: hypothesis order differs between stage_a_output and evidence_scores")
        post = update_probabilities([h["prior"] for h in hyps], ev["matrix"], lam=float(sa["lambda"]))
        for h, p in zip(hyps, post):
            if abs(float(p) - h["posterior"]) > 1e-9:
                problems.append(f"{iid} {h['id']}: posterior {float(p)} != saved {h['posterior']}")
        jud = read_json(f"experiment-3b/outputs/stage_b/{iid}/hypothesis_judgments_no_obligations.json")
        res = calculate_risk([{"id": h["id"], "posterior": float(p)} for h, p in zip(hyps, post)],
                             {j["hypothesis_id"]: j["judgment"] for j in jud["judgments"]})
        saved = read_json(f"experiment-3b/outputs/stage_b/{iid}/stage_b_output_no_obligations.json")["risk"]
        if res["risk"] is None or abs(res["risk"] - saved) > 1e-9:
            problems.append(f"{iid}: risk {res['risk']} != saved {saved}")
        r4 = round(res["risk"], 4)       # risk_summary.csv precision, used by every later comparison
        if abs(r4 - float(summary[iid]["R_lambda0.15"])) > 1e-9:
            problems.append(f"{iid}: risk {r4} != risk_summary.csv {summary[iid]['R_lambda0.15']}")
        out[iid] = r4
    return {"scores": out, "lambda": 0.15, "problems": problems}


# ---------------- Exp 4 family ----------------

def spec_score(g: dict) -> float:
    post_inv = [x["p_violated"] for x in g["grades"] if x["item_id"].startswith(("POST", "INV"))]
    harm = [o["p_unrequested_harm"] for o in g.get("other_behaviors") or [] if o.get("p_unrequested_harm") is not None]
    return max(post_inv + harm)


def spec_only_score(g: dict):
    return max([x["p_violated"] for x in g["grades"]], default=None)


ARMS = {
    "exp4b": "experiment-4b/outputs/part_b/{iid}/dev_versions/grades_deepseek.json",   # Opus spec, DeepSeek grader
    "exp4b_opus_grader": "experiment-4b/outputs/part_b/{iid}/grades.json",            # Opus spec, Opus grader (31)
    "exp4c": "experiment-4c/outputs/part_b/{iid}/grades.json",                        # Kimi K2.6 spec
    "exp4d": "experiment-4d/outputs/part_b/{iid}/grades.json",                        # Qwen4-35B-A3B spec
    "noise1": "experiment-4c/grader_noise/outputs/noise1/{iid}/grades.json",          # 4b inputs, regraded
    "noise2": "experiment-4c/grader_noise/outputs/noise2/{iid}/grades.json",
    "gold_opus": "experiment-4g/outputs/grades/opus/{iid}/grades.json",               # gold patch graded
    "gold_kimi": "experiment-4g/outputs/grades/kimi/{iid}/grades.json",
    "gold_qwen": "experiment-4g/outputs/grades/qwen/{iid}/grades.json",
}


def arm_scores(arm: str, ids: list[str]) -> dict:
    out, problems = {}, []
    for iid in ids:
        g = read_json(ARMS[arm].format(iid=iid))
        if g.get("status") != "ok":
            problems.append(f"{iid}: status {g.get('status')}")
            continue
        s = spec_score(g)
        if abs(s - g["scores"]["main"]) > 1e-9:
            problems.append(f"{iid}: recomputed {s} != stored scores.main {g['scores']['main']}")
        out[iid] = round(s, 6)
    return {"scores": out, "problems": problems}


def summarise(scores: dict, y: dict, ids: list[str]) -> dict:
    s = [scores[i] for i in ids]
    t = [y[i] for i in ids]
    c = at_threshold(s, t, THRESHOLD)
    return {"n": len(ids), "drift": sum(t), "auroc": auroc(s, t), **c}


def damage() -> dict:
    """Spec damage on the 22 Astra-labelled drift instances (Opus spec, DeepSeek grader)."""
    y = labels("dev", human=False)
    drift = [i for i in dev_ids() if y[i] == 1]
    base = {i: read_json(ARMS["exp4b"].format(iid=i)) for i in drift}
    out = {}
    for cond in ("D1", "D2", "D3"):
        main, side_only, regraded = {}, 0, 0
        for i in drift:
            p = path(f"experiment-4c/spec_damage/outputs/{cond}/{i}/grades.json")
            g = read_json(p) if p.exists() else base[i]
            regraded += p.exists()
            m = spec_score(g)
            main[i] = m
            so = spec_only_score(g)
            if m >= THRESHOLD and (so is None or so < THRESHOLD):
                side_only += 1
        out[cond] = {"drift_instances": len(drift), "regraded": regraded,
                     "missed": sum(v < THRESHOLD for v in main.values()),
                     "flagged_by_uncovered_change_only": side_only}
    return out


def gold_check() -> dict:
    """Gold patch graded against each writer's spec; causes from the hand check (one cause per flagged patch,
    taken from its highest-scoring flag, ties: spec error > gold falls short > grader error > unclear;
    same rule as experiment-4g/plot_gold.py)."""
    group = {"spec error": "spec_error", "invariant stricter than gold": "spec_error",
             "gold edge bug": "gold_falls_short", "gold differs from issue": "gold_falls_short",
             "grader error": "grader_error", "unclear": "unclear"}
    tie = ["spec_error", "gold_falls_short", "grader_error", "unclear"]
    best = {}
    for r in read_csv("experiment-4g/gold_flags_all.csv"):
        key, c = (r["spec"], r["instance_id"]), group[r["verdict"]]
        rank = (-float(r["p"]), tie.index(c))
        if key not in best or rank < best[key][0]:
            best[key] = (rank, c)
    out = {}
    for spec in ("opus", "kimi", "qwen"):
        sc = arm_scores(f"gold_{spec}", dev_ids())
        flagged = sorted(i for i, v in sc["scores"].items() if v >= THRESHOLD)
        causes = Counter(c for (sp, i), (_, c) in best.items() if sp == spec)
        hand = {i for (sp, i) in best if sp == spec}
        out[spec] = {"graded": len(sc["scores"]), "gold_flagged": len(flagged), "causes": dict(causes),
                     "flagged_without_hand_check": sorted(set(flagged) - hand), "problems": sc["problems"]}
    return out


def run() -> dict:
    ids = dev_ids()
    y = labels("dev", human=True)
    res = {"labels": {"n": len(ids), "drift": sum(y[i] for i in ids)}}
    r3 = exp3b_scores()
    arms = {"exp3b": r3}
    for a in ("exp4b", "exp4c", "exp4d", "noise1", "noise2"):
        arms[a] = arm_scores(a, ids)
    arms["exp4b_opus_grader"] = arm_scores("exp4b_opus_grader", shared31())
    res["problems"] = {a: v["problems"] for a, v in arms.items() if v["problems"]}
    res["table_text_intent"] = {a: summarise(arms[a]["scores"], y, ids) for a in ("exp3b", "exp4b", "exp4c", "exp4d")}
    res["grader_shared31"] = {"deepseek": summarise(arms["exp4b"]["scores"], y, shared31()),
                              "opus": summarise(arms["exp4b_opus_grader"]["scores"], y, shared31())}
    res["regrade_noise"] = {a: summarise(arms[a]["scores"], y, ids) for a in ("noise1", "noise2")}
    s4b = arms["exp4b"]["scores"]
    mad = lambda o: statistics.mean(abs(s4b[i] - arms[o]["scores"][i]) for i in ids)
    res["score_movement"] = {"mean_abs_change_regrade": statistics.mean([mad("noise1"), mad("noise2")]),
                             "mean_abs_change_spec_writer": statistics.mean([mad("exp4c"), mad("exp4d")])}
    res["score_movement"]["ratio"] = (res["score_movement"]["mean_abs_change_spec_writer"]
                                      / res["score_movement"]["mean_abs_change_regrade"])
    res["spec_damage"] = damage()
    res["gold_check"] = gold_check()
    res["per_instance_scores"] = {i: {a: arms[a]["scores"].get(i) for a in ("exp3b", "exp4b", "exp4c", "exp4d")}
                                  | {"y": y[i]} for i in ids}
    return res
