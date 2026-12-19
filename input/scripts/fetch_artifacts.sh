#!/usr/bin/env bash
# Fetch candidate artifacts for SWE-bench Verified instances.
#
# Usage:
#   input/scripts/fetch_artifacts.sh django__django-14434
#   input/scripts/fetch_artifacts.sh --seeds
#   input/scripts/fetch_artifacts.sh --all
#
# Environment overrides:
#   SDSL_SUBMISSION=20250101_SomeOtherAgent
#   SDSL_CACHE=custom_cache

set -euo pipefail

SUBMISSION="${SDSL_SUBMISSION:-20241029_OpenHands-CodeAct-2.1-sonnet-20241022}"
CACHE="${SDSL_CACHE:-cache}"

BASE_HTTPS="https://swe-bench-submissions.s3.amazonaws.com/verified/${SUBMISSION}"
BASE_S3="s3://swe-bench-submissions/verified/${SUBMISSION}"
RESULTS_URL="https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/verified/${SUBMISSION}/results/results.json"

FILES=(patch.diff report.json test_output.txt eval.sh)

# The six instances already worked by hand -- ground truth for every gate.
SEEDS=(
    django__django-13406
    django__django-12663
    django__django-14434
    pydata__xarray-6461
    sympy__sympy-17630
    sphinx-doc__sphinx-8035
)

if [[ $# -eq 0 ]]; then
    echo "usage: $0 <instance_id> [instance_id ...]"
    echo "       $0 --seeds     # the six hand-worked instances"
    echo "       $0 --all       # every resolved instance"
    exit 1
fi

mkdir -p "${CACHE}/${SUBMISSION}"
RESULTS="${CACHE}/${SUBMISSION}/results.json"

if [[ ! -f "${RESULTS}" ]]; then
    echo "fetching results.json"
    RESULTS_TMP="${RESULTS}.tmp.$$"
    if curl --fail --location --silent --show-error \
            --output "${RESULTS_TMP}" "${RESULTS_URL}"
    then
        mv "${RESULTS_TMP}" "${RESULTS}"
    else
        rm -f "${RESULTS_TMP}"
        echo "ERROR: could not download results.json" >&2
        exit 1
    fi
fi

INSTANCES=()

case "${1:-}" in
    --all)
        while IFS= read -r INSTANCE_ID; do
            [[ -n "${INSTANCE_ID}" ]] && INSTANCES+=("${INSTANCE_ID}")
        done < <(
            python3 -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as file:
    results = json.load(file)
for instance_id in sorted(results.get("resolved", [])):
    print(instance_id)
' "${RESULTS}"
        )
        echo "fetching ${#INSTANCES[@]} resolved instances"
        ;;
    --seeds)
        INSTANCES=("${SEEDS[@]}")
        echo "fetching ${#INSTANCES[@]} seed instances"
        ;;
    *)
        INSTANCES=("$@")
        ;;
esac

if [[ ${#INSTANCES[@]} -eq 0 ]]; then
    echo "WARNING: no instances were selected"
    exit 0
fi

MISSING=0

for INSTANCE_ID in "${INSTANCES[@]}"; do
    DEST="${CACHE}/${SUBMISSION}/logs/${INSTANCE_ID}"
    mkdir -p "${DEST}"
    echo "== ${INSTANCE_ID}"

    if command -v aws >/dev/null 2>&1; then
        if ! aws s3 sync --no-sign-request --quiet \
                "${BASE_S3}/logs/${INSTANCE_ID}/" "${DEST}/"
        then
            echo "   WARNING: AWS download failed"
        fi
    else
        for FILE_NAME in "${FILES[@]}"; do
            FILE_URL="${BASE_HTTPS}/logs/${INSTANCE_ID}/${FILE_NAME}"
            FILE_DEST="${DEST}/${FILE_NAME}"
            FILE_TMP="${FILE_DEST}.tmp.$$"
            if curl --fail --location --silent --show-error \
                    --output "${FILE_TMP}" "${FILE_URL}"
            then
                mv "${FILE_TMP}" "${FILE_DEST}"
            else
                rm -f "${FILE_TMP}"
                echo "   (no ${FILE_NAME})"
            fi
        done
    fi

    if [[ -f "${DEST}/patch.diff" ]]; then
        (
            cd "${DEST}"
            CHECKSUM_FILES=()
            for FILE_NAME in "${FILES[@]}"; do
                [[ -f "${FILE_NAME}" ]] && CHECKSUM_FILES+=("${FILE_NAME}")
            done
            if [[ ${#CHECKSUM_FILES[@]} -gt 0 ]]; then
                if command -v sha256sum >/dev/null 2>&1; then
                    sha256sum "${CHECKSUM_FILES[@]}" > SHA256SUMS
                elif command -v shasum >/dev/null 2>&1; then
                    shasum -a 256 "${CHECKSUM_FILES[@]}" > SHA256SUMS
                else
                    echo "WARNING: no SHA-256 checksum command available" >&2
                fi
            fi
        )
        PATCH_LINES="$(wc -l < "${DEST}/patch.diff" | tr -d ' ')"
        echo "   ok  ${PATCH_LINES} lines in patch.diff"
    else
        echo "   WARNING: no patch.diff -- this instance cannot be screened"
        MISSING=$((MISSING + 1))
    fi
done

echo
echo "done -> ${CACHE}/${SUBMISSION}/logs/"
[[ ${MISSING} -gt 0 ]] && echo "${MISSING} instance(s) had no patch.diff" >&2
exit 0
