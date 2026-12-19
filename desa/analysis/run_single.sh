#!/bin/bash
# Ablation V-single (plan: desa/analysis/ablation_phase1_plan.md): one LLM call writes the tests, then they run once
# untraced on buggy / gold / candidate.
# Usage (batches, or one list file): bash desa/analysis/run_single.sh [BATCH ...]   (default: 00-16 = all 78)
# 4 in parallel; a rerun skips finished work. Then: python desa/analysis/ablation_single_score.py
# Run from the SDSL root with the venv on and OPENROUTER_API_KEY set.
cd "$(dirname "$0")/../.."
mkdir -p logs/ablation
BATCHES=("${@:-00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16}"); BATCHES=(${BATCHES[@]})
# GEN_ONLY=1: only the LLM calls (no sandbox; can use a high P), e.g.  GEN_ONLY=1 P=10 bash ... ; then run again without it.
one() {
  id="$1"
  if [ -n "$GEN_ONLY" ]; then
    [ -f "desa_out/ablation_single/$id/suite.json" ] && exit 0
    if python -m desa.ablation_single --instance-id "$id" --generate-only > "logs/ablation/$id.single_gen.log" 2>&1; then echo "generated $id"; else echo "FAILED $id"; fi
    exit 0
  fi
  [ -f "desa_out/ablation_single/$id/runs/candidate.json" ] && exit 0
  if python -m desa.ablation_single --instance-id "$id" >> "logs/ablation/$id.single.log" 2>&1; then echo "done $id"; else echo "FAILED $id"; fi
}
export -f one
if [ -f "${BATCHES[0]}" ]; then ids=$(grep -v '^\s*$' "${BATCHES[0]}")      # a list file, e.g. desa/analysis/sample30_dev.txt
else ids=$(for b in "${BATCHES[@]}"; do cat "experiment-6/exp_population/batches/batch_$b.txt"; done | grep -v '^\s*$'); fi
echo "batches ${BATCHES[*]}: $(echo "$ids" | wc -l | tr -d ' ') instances"
echo "$ids" | xargs -n 1 -P "${P:-4}" bash -c 'one "$1"' _
n=0; for id in $ids; do [ -f "desa_out/ablation_single/$id/runs/candidate.json" ] && n=$((n+1)); done
echo "finished: $n / $(echo "$ids" | wc -l | tr -d ' ')"
