#!/bin/bash
# Ablation V-single, end to end: the one-call suites through Phase 2 (traced runs on buggy / gold / candidate) and
# then the trace reviewer, with desa/config/ablation_single.yaml (separate folders: desa_out/ablation_single_phase2,
# desa_out/review_ablation/single; no main result is touched).
# NO_REVIEW=1: Phase 2 only, no trace reviewer.
# Usage: [P=2] [NO_REVIEW=1] bash desa/analysis/run_single_phase2.sh desa/analysis/sample30_dev.txt
# A rerun skips finished steps. Run from the SDSL root with the venv on and OPENROUTER_API_KEY set.
cd "$(dirname "$0")/../.."
mkdir -p logs/ablation
export CFG=desa/config/ablation_single.yaml
one() {
  id="$1"; log="logs/ablation/$id.single_p2.log"
  [ -f "$CFG" ] || { echo "FAILED $id: config $CFG not found (refusing to write into the main folders)"; exit 0; }
  if [ ! -f "desa_out/ablation_single_phase2/$id/latest.txt" ]; then
    python -u -m desa.phase2 --instance-id "$id" --config "$CFG" --suite "desa_out/ablation_single/$id/suite.json" >> "$log" 2>&1 \
      || { echo "FAILED phase2 $id"; exit 0; }
  fi
  [ -n "$NO_REVIEW" ] && { echo "done $id (phase 2 only)"; exit 0; }
  if [ ! -f "desa_out/review_ablation/single/$id/latest.txt" ]; then
    python -u -m desa.reviewer --instance-id "$id" --config "$CFG" >> "$log" 2>&1 || { echo "FAILED reviewer $id"; exit 0; }
  fi
  echo "done $id"
}
export -f one
ids=$(grep -v '^\s*$' "${1:-desa/analysis/sample30_dev.txt}")
echo "$(echo "$ids" | wc -l | tr -d ' ') instances"
echo "$ids" | xargs -n 1 -P "${P:-2}" bash -c 'one "$1"' _
n=0; for id in $ids; do f="desa_out/review_ablation/single/$id/latest.txt"; [ -n "$NO_REVIEW" ] && f="desa_out/ablation_single_phase2/$id/latest.txt"; [ -f "$f" ] && n=$((n+1)); done
echo "finished: $n / $(echo "$ids" | wc -l | tr -d ' ')"
