"""Ablation V-single (plan: desa/analysis/ablation_phase1_plan.md): the whole Phase 1 block (anchor / adversary
loop, validator, path check, stop rule) replaced by ONE LLM call. The call gets the issue, the audited Stage 2
evidence (same Stage 2 run as the loop used) and T0 as a set-up example, with the original one-shot prompt
(prompts/generate_tests.md, desa-generate-tests-v1) and the anchor's model and settings (config loop.anchor).
Its tests are run once, untraced, on buggy, gold and candidate. Nothing is checked on buggy before the run.

  python -m desa.ablation_single --instance-id ID [--prompt-only]
Writes desa_out/ablation_single/<id>/: suite.json, tests/, repro/, generation_raw.json, runs/<version>.json.
Read by no rule; scored by desa/analysis/ablation_single_score.py.
"""
import argparse
import json
import shutil
import time
from pathlib import Path

from desa.generate import ROOT, SAFE_ID, load_cfg, load_instance, load_prompt, load_evidence, render_evidence
from desa.keys import validate_key
from desa.runner import run_version, save
from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig
from fault_localization.parsing import extract_json

OUT = ROOT / "desa_out" / "ablation_single"
VERSIONS = ("buggy", "gold", "candidate")


def loop_suite(cfg, iid):
    base = ROOT / cfg["paths"]["loop_out"] / iid
    d = base / (base / "latest.txt").read_text(encoding="utf-8").strip()
    return json.loads((d / "suite.json").read_text(encoding="utf-8")), d


def build_prompt(cfg, iid):
    """The one call's messages and settings (shared by the normal path and the Batch API path)."""
    inst = load_instance(cfg, iid)
    lsuite, ldir = loop_suite(cfg, iid)
    evidence, ev_src, run = load_evidence(cfg, iid, lsuite.get("stage2_run"))
    t0 = next((x for x in lsuite["inputs"] if x["id"] == "T0"), None)
    t0_text = (ldir / t0["file"]).read_text(encoding="utf-8") if t0 else None
    g = cfg["generator"]
    version, system, template, sha = load_prompt()
    user = (template.replace("{N_MIN}", str(g["n_min"])).replace("{N_MAX}", str(g["n_max"]))
            .replace("{ISSUE}", inst["problem_statement"])
            .replace("{EVIDENCE}", render_evidence(evidence, g["evidence_lines"]))
            .replace("{EXAMPLES}", f"# reproduce.py\n{t0_text[:g['example_chars']]}" if t0_text else "(none)"))
    A = cfg["loop"]["anchor"]
    rc = RoleConfig(model=A["model"], reasoning=A.get("reasoning"), max_tokens=A["max_tokens"],
                    temperature=A.get("temperature"), seed=A.get("seed"), provider=A.get("provider"),
                    timeout_seconds=A["timeout_seconds"])
    meta = {"prompt_version": version, "prompt_sha256": sha, "evidence_source": ev_src, "stage2_run": run,
            "loop_suite": str(ldir.relative_to(ROOT)), "t0": t0, "t0_text": t0_text,
            "focus": lsuite.get("focus")}   # fixed before the loop; used by traced runs
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], rc, meta


def write_suite(iid, text, errors, meta, model, llm_totals, via):
    raw = None
    if text:
        try:
            raw = extract_json(text)
        except ValueError as e:
            errors = errors + [f"no JSON in the answer: {str(e)[:500]}"]
    t0, t0_text = meta["t0"], meta["t0_text"]
    out = OUT / iid
    if out.exists():
        shutil.rmtree(out)
    (out / "tests").mkdir(parents=True)
    (out / "repro").mkdir(parents=True)
    (out / "generation_raw.json").write_text(json.dumps({"text": text, "errors": errors}, indent=1), encoding="utf-8")
    inputs, rejected = [], []
    if t0:
        (out / "repro" / "reproduce.py").write_text(t0_text, encoding="utf-8")
        inputs.append({**{k: t0.get(k) for k in ("id", "title", "category")}, "file": "repro/reproduce.py",
                       "role": "reproduction", "expectations": []})
    for t in (raw or {}).get("tests") or []:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("id", ""))
        probs = validate_key(t)              # format only (same as in the loop); no run on buggy
        if not SAFE_ID.match(tid) or tid == "T0" or any(x["id"] == tid for x in inputs):
            probs.append(f"bad or repeated id {tid!r}")
        if "desa_obs" not in str(t.get("script", "")):
            probs.append("script does not use desa_obs")
        if probs:
            rejected.append({"id": tid, "problems": probs})
            continue
        (out / "tests" / f"{tid}.py").write_text(t["script"], encoding="utf-8")
        rec = {k: t.get(k) for k in ("id", "title", "category", "evidence", "level", "basis", "allowed_variation",
                                     "unspecified", "expectations")}
        rec.update(file=f"tests/{tid}.py", role="single")
        inputs.append(rec)
    suite = {"instance_id": iid, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "ablation": "V-single",
             "generated_via": via, "prompt_version": meta["prompt_version"], "prompt_sha256": meta["prompt_sha256"],
             "model": model, "evidence_source": meta["evidence_source"], "stage2_run": meta["stage2_run"],
             "loop_suite": meta["loop_suite"], "focus": meta.get("focus"), "errors": errors, "rejected": rejected, "inputs": inputs,
             "llm_totals": llm_totals}
    (out / "suite.json").write_text(json.dumps(suite, indent=2), encoding="utf-8")
    print(f"{iid}: {len(inputs) - (1 if t0 else 0)} tests (+T0: {bool(t0)}), rejected {len(rejected)}"
          + (f", ERRORS {len(errors)}" if errors else ""), flush=True)
    return suite


def generate(cfg, iid, prompt_only=False):
    msgs, rc, meta = build_prompt(cfg, iid)
    if prompt_only:
        print(msgs[0]["content"] + "\n\n" + msgs[1]["content"] + f"\n\n[{len(msgs[1]['content'])} chars]")
        return None
    client = OpenRouterClient(ROOT / cfg["paths"]["llm_cache"], ROOT / cfg["paths"]["models_snapshot"])
    text, errors = "", []
    for _ in range(int(cfg["generator"].get("attempts", 2))):
        try:
            text = client.chat(msgs, rc, role="ablation_single", prompt_hash=meta["prompt_sha256"], json_mode=True).text
            extract_json(text)
            break
        except (LLMError, ValueError) as e:
            errors.append(str(e)[:3000])
    return write_suite(iid, text, errors, meta, rc.model, dict(client.totals.__dict__), via="sync")


def run(cfg, iid):
    d = OUT / iid
    suite = json.loads((d / "suite.json").read_text(encoding="utf-8"))
    inst = load_instance(cfg, iid)
    for v in VERSIONS:
        if (d / "runs" / f"{v}.json").exists():
            continue
        res = run_version(cfg, iid, v, d, suite["inputs"], 1, False, inst=inst)
        save(cfg, iid, v, res, out=d / "runs")
        print(f"{iid} {v}: " + (res.get("error") or f"{len(res.get('inputs') or {})} inputs, {res.get('seconds')}s"), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--prompt-only", action="store_true", help="print the prompt and stop (no LLM, no sandbox)")
    ap.add_argument("--generate-only", action="store_true", help="write the suite (one LLM call) and stop; no sandbox")
    a = ap.parse_args()
    cfg = load_cfg()
    if a.prompt_only:
        generate(cfg, a.instance_id, prompt_only=True)
        return
    if not (OUT / a.instance_id / "suite.json").exists():
        if generate(cfg, a.instance_id) is None:
            return
    if a.generate_only:
        return
    run(cfg, a.instance_id)


if __name__ == "__main__":
    main()
