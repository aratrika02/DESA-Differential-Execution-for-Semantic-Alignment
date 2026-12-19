#!/usr/bin/env bash
# Full DESA pipeline for ONE instance, same settings as batches 00-10 (2026-12-13). Stops at the first failing step.
# Steps 0-2 as for the 48: base checkout, reproducer, reproduction hints (no LLM), reproduction gold check
# (grader-side, evaluation only, never shown to an agent), fault localization with reproduction hints.
# Usage (SDSL root, venv on, OPENROUTER_API_KEY set): bash desa/run_full.sh INSTANCE_ID
# UNTIL=<step name> (e.g. UNTIL=2_floc) stops after that step (marker <id>.until_<step>); a later run without
# UNTIL resumes from the next step.
# Log: logs/full/<id>.log ; step markers: logs/full/<id>.<step>.ok ; finished: logs/full/<id>.done
set -o pipefail
id="$1"; L=logs/full; mkdir -p "$L"; log="$L/$id.log"
step() {                      # step NAME CMD...: skip if already ok, else run and mark
  name="$1"; shift
  [ -n "$STOPPED" ] && return 1
  if [ -f "$L/$id.$name.ok" ]; then
    echo "[$id] $name: already ok" >> "$log"
    if [ -n "$UNTIL" ] && [ "$UNTIL" = "$name" ]; then touch "$L/$id.until_$name"; STOPPED=1; return 1; fi
    return 0
  fi
  echo "[$id] $name: start $(date +%H:%M:%S)" >> "$log"
  if "$@" >> "$log" 2>&1; then touch "$L/$id.$name.ok"; echo "[$id] $name: ok $(date +%H:%M:%S)" >> "$log"
  else echo "[$id] $name: FAILED $(date +%H:%M:%S)" >> "$log"; touch "$L/$id.failed"; return 1; fi
  if [ -n "$UNTIL" ] && [ "$UNTIL" = "$name" ]; then touch "$L/$id.until_$name"; STOPPED=1; return 1; fi
}
repro_ok() {                  # the reproducer exits 0 even on llm_error: treat that as a failed step
  python -m reproduction.cli run --instance-id "$id" &&
  python - "$id" <<'PY'
import json, sys
from pathlib import Path
b = Path("repro_out") / sys.argv[1]
r = json.loads((b / (b / "latest.txt").read_text().strip() / "reproduction.json").read_text())
print("reproduction status:", r.get("status"))
sys.exit(1 if r.get("status") == "llm_error" else 0)
PY
}
floc_ok() {                   # the localizer exits 0 even when its LLM calls fail (stop=step_failed, 0 calls)
  out=$(python -m fault_localization.cli run --instance-id "$id" --config fault_localization/config/deepseek_off.yaml --hints repro --out fault_loc_eval/runs_deepseek_off_hints 2>&1)
  rc=$?; echo "$out"
  [ $rc -eq 0 ] && ! echo "$out" | grep -q "stop=step_failed, steps=[0-9]*, calls=0 "
}
llm_ok() {                    # run a DESA LLM step; fail it if the output shows no verdict (e.g. 403 budget, 401 key)
  out=$("$@" 2>&1); rc=$?; echo "$out"
  [ $rc -eq 0 ] && ! echo "$out" | grep -q "misaligned=None\|regression_found=None\|Error code: 40[13]"
}
rm -f "$L/$id.failed" "$L/$id".until_*
step 0_base       python -m fault_localization.prepare_base --ids "$id" &&
step 1_repro      repro_ok &&
step 1b_hints     python -m reproduction.hints --ids "$id" &&
step 1c_repro_gold python -m reproduction.gold_check --ids "$id" &&
step 2_floc       floc_ok &&
step 3_stage2     python -m code_analysis.cli run --instance-id "$id" &&
step 4_auditor    python -m code_analysis.auditor --instance-id "$id" &&
step 5_loop       python -m desa.loop --instance-id "$id" &&
step 6_goldcheck  python -m desa.key_check --instance-id "$id" &&
step 7_phase2     python -m desa.phase2 --instance-id "$id" &&
step 8_regression llm_ok python -m desa.regression --instance-id "$id" &&
step 9_trace      llm_ok python -m desa.reviewer --instance-id "$id" &&
step 10_impl      llm_ok python -m desa.level_agents --level implementation --instance-id "$id" &&
date > "$L/$id.done"
