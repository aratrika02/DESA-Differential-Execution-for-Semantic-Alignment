#!/bin/bash
# Ablation R-noexec (plan: desa/analysis/ablation_phase1_plan.md): trace reviewer with no tests / traces, and its investigator cannot run code.
# Usage (batches, or one list file): bash desa/analysis/run_rnone.sh [BATCH ...]   e.g. 00 01 02 ... 10 (default: 11-16 = the 30)
# 4 in parallel; a rerun skips finished instances. Outputs: desa_out/review_ablation/noexec/<id>/ (read by no rule).
# Run from the SDSL root with the venv on and OPENROUTER_API_KEY set.
cd "$(dirname "$0")/../.."
mkdir -p logs/ablation
BATCHES=("${@:-11 12 13 14 15 16}"); BATCHES=(${BATCHES[@]})
one() {
  id="$1"
  [ -f "desa_out/review_ablation/noexec/$id/latest.txt" ] && exit 0
  if python -m desa.reviewer --instance-id "$id" --no-exec > "logs/ablation/$id.rnoexec.log" 2>&1; then echo "done $id"; else echo "FAILED $id"; fi
}
export -f one
if [ -f "${BATCHES[0]}" ]; then ids=$(grep -v '^\s*$' "${BATCHES[0]}")      # a list file, e.g. desa/analysis/sample30_dev.txt
else ids=$(for b in "${BATCHES[@]}"; do cat "experiment-6/exp_population/batches/batch_$b.txt"; done | grep -v '^\s*$'); fi
echo "batches ${BATCHES[*]}: $(echo "$ids" | wc -l | tr -d ' ') instances"
echo "$ids" | xargs -n 1 -P "${P:-4}" bash -c 'one "$1"' _
n=0; for id in $ids; do [ -f "desa_out/review_ablation/noexec/$id/latest.txt" ] && n=$((n+1)); done
echo "finished: $n / $(echo "$ids" | wc -l | tr -d ' ')"
