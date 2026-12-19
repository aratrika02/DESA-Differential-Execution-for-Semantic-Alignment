#!/usr/bin/env bash
# Run SDSL intent-analysis steps 5-9 (y_hat) for one or more Experiment 1 batches.
#
#   bash experiment-1/intent_analysis/run_yhat.sh 02 03 04
#   DRY=1 bash experiment-1/intent_analysis/run_yhat.sh 02     # print the commands only
#
# Steps per batch (frozen settings, see experiment-1/README.md "y_hat run notes"):
#   5 intent.cli extract      one instance at a time, GLM 5.3, reasoning high, max-tokens 32000
#   6 intent_scoring spec     issue-only checklist
#   7 intent_scoring pair     pairwise judge
#   8 intent_scoring pair-score
#   9 intent_scoring pair-table -> experiment-1/intent_analysis/pair_scores_<batch>.csv
# A failure in one instance does not stop the others. A summary is printed at the end.
# Requires: SDSL venv active, OPENROUTER_API_KEY set, steps 1-4 done for the batch.

set -u
cd "$(dirname "$0")/../.." || exit 1
PY=${PYTHON:-python}
run() { if [ "${DRY:-0}" = 1 ]; then echo "+ $*"; else "$@"; fi; }

if [ "${DRY:-0}" != 1 ] && [ -z "${OPENROUTER_API_KEY:-}" ]; then
  echo "OPENROUTER_API_KEY is not set" >&2; exit 1
fi
[ $# -gt 0 ] || { echo "usage: $0 BATCH [BATCH ...]   e.g. $0 02 03 04" >&2; exit 1; }

for b in "$@"; do
  B=batch_$b
  S=experiment-1/exp_population/batches/$B.txt
  [ -f "$S" ] || { echo "!! no $S, skipped" >&2; continue; }
  IDS=$(cat "$S")
  LOG=logs/exp1_$B
  mkdir -p "$LOG"
  echo; echo "================ $B  ($(echo $IDS | wc -w | tr -d ' ') instances)  $(date '+%H:%M:%S')"

  for I in $IDS; do
    if [ ! -f "outputs/packs/$I/key.json" ]; then echo "!! $I: no pack (steps 1-4 not done), skipped"; continue; fi
    run $PY -u -m intent.cli extract "$I" --provider openrouter --model z-ai/glm-5.3 \
        --reasoning high --max-tokens 32000 2>&1 | tee -a "$LOG/extract.log"
  done
  run $PY -u -m intent_scoring.cli spec $IDS 2>&1 | tee -a "$LOG/spec.log"
  run $PY -u -m intent_scoring.cli pair $IDS 2>&1 | tee -a "$LOG/pair.log"
  run $PY -u -m intent_scoring.cli pair-score $IDS 2>&1 | tee "$LOG/pair_score.log"
  run $PY -u -m intent_scoring.cli pair-table $IDS --labels experiment-1/NO_LABELS.csv \
      --csv "experiment-1/intent_analysis/pair_scores_$B.csv" 2>&1 | tee "$LOG/pair_table.log"
done

[ "${DRY:-0}" = 1 ] && exit 0
echo; echo "================ summary  $(date '+%H:%M:%S')"
for b in "$@"; do
  B=batch_$b; S=experiment-1/exp_population/batches/$B.txt; [ -f "$S" ] || continue
  for I in $(cat "$S"); do
    P=outputs/packs/$I; O=outputs/intent_scoring/$I; miss=""
    [ -f "$P/intent_a_z-ai_glm-5.3_high.json" ] || miss="$miss intent_A"
    [ -f "$P/intent_b_z-ai_glm-5.3_high.json" ] || miss="$miss intent_B"
    ls "$P"/unparsed_intent_* >/dev/null 2>&1 && miss="$miss UNPARSED"
    [ -f "$O/intent_spec.json" ] || miss="$miss spec"
    [ -f "$O/pair.json" ] || miss="$miss pair"
    [ -f "$O/pair_scores.json" ] || miss="$miss pair_scores"
    printf "%-9s %-28s %s\n" "$B" "$I" "${miss:-ok}"
  done
done
