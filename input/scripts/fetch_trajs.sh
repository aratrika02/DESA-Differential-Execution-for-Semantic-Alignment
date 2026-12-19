#!/usr/bin/env bash
# Download OpenHands trajectories (agent steps + thoughts) for SWE-bench Verified instances.
# Saves each one as cache/<submission>/logs/<instance_id>/trajectory.json
#
# Usage:
#   input/scripts/fetch_trajs.sh                      # every instance already in cache/<submission>/logs/
#   input/scripts/fetch_trajs.sh django__django-13406 # specific instances

set -euo pipefail

SUBMISSION="${SDSL_SUBMISSION:-20241029_OpenHands-CodeAct-2.1-sonnet-20241022}"
CACHE="${SDSL_CACHE:-cache}"
BASE="https://swe-bench-submissions.s3.amazonaws.com/verified/${SUBMISSION}/trajs"
LOGS="${CACHE}/${SUBMISSION}/logs"

if [[ $# -gt 0 ]]; then
    INSTANCES=("$@")
else
    INSTANCES=()
    for d in "${LOGS}"/*/; do INSTANCES+=("$(basename "$d")"); done
fi

ok=0; skipped=0; failed=0
for ID in "${INSTANCES[@]}"; do
    DEST="${LOGS}/${ID}/trajectory.json"
    mkdir -p "${LOGS}/${ID}"
    if [[ -s "${DEST}" ]]; then skipped=$((skipped+1)); continue; fi
    if curl --fail --location --silent --show-error -o "${DEST}.tmp" "${BASE}/${ID}.json"; then
        mv "${DEST}.tmp" "${DEST}"; ok=$((ok+1))
    else
        rm -f "${DEST}.tmp"; echo "no trajectory: ${ID}"; failed=$((failed+1))
    fi
done
echo "downloaded ${ok}, already had ${skipped}, missing ${failed}"
