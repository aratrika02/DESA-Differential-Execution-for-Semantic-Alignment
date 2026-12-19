#!/usr/bin/env bash
#
# Run the six per-instance commands and save one labelled report each.
#
#   bash static_analysis/scripts/run_report.sh                     # the five seeds
#   bash static_analysis/scripts/run_report.sh django__django-12663
#   bash static_analysis/scripts/run_report.sh a b c               # any subset
#
# Writes outputs/report-<instance>.txt, one section per command, each section
# headed by the exact command line that produced it and its exit status.
#
# WHY EXIT STATUS IS RECORDED
# ---------------------------
# A command that fails prints its error into the report and the next section
# starts as if nothing happened. Reading the file later, a failed command and
# a command that legitimately found nothing look identical -- which is the
# same silent-absence problem the fact layer exists to refuse. Every section
# ends with its status so a reader can tell the two apart.
#
# `set -e` is deliberately NOT used: one failing command must not abandon the
# remaining five, or the report is missing sections with no record of why.

cd "$(dirname "$0")/../.." || exit 1

# Which interpreter to run the layer with. Defaults to whatever `python` means
# in the active environment, which is the venv when one is activated. Override
# when it is not:  PYTHON=.venv/bin/python bash static_analysis/scripts/run_report.sh
PY="${PYTHON:-python}"

INSTANCES=("$@")
if [ ${#INSTANCES[@]} -eq 0 ]; then
  INSTANCES=(
    django__django-14434
    django__django-12663
    django__django-13406
    pydata__xarray-6461
    sphinx-doc__sphinx-8035
  )
fi

mkdir -p outputs

run_section() {          # $1 = report path, $2 = step label, rest = command
  local report="$1" label="$2"; shift 2
  {
    echo ""
    echo "########################################################################"
    echo "# $label"
    echo "# \$ $*"
    echo "# $(date '+%Y-%m-%d %H:%M:%S')"
    echo "########################################################################"
    echo ""
  } >> "$report"

  "$@" >> "$report" 2>&1
  local status=$?

  {
    echo ""
    if [ $status -eq 0 ]; then
      echo "# --- end $label (exit 0) ---"
    else
      echo "# --- end $label (EXIT $status -- THIS COMMAND FAILED) ---"
    fi
  } >> "$report"
  return $status
}

for I in "${INSTANCES[@]}"; do
  REPORT="outputs/report-$I.txt"
  : > "$REPORT"          # truncate: a report is always a whole run, never a
                         # mixture of this run and a previous one
  {
    echo "########################################################################"
    echo "# INSTANCE: $I"
    echo "# generated: $(date '+%Y-%m-%d %H:%M:%S')"
    echo "# codeql:    $(codeql version --format=terse 2>/dev/null || echo 'not on PATH')"
    echo "########################################################################"
  } >> "$REPORT"

  echo "== $I"

  # 1 is the only one that computes anything; 2-6 read what it wrote.
  run_section "$REPORT" "[1/6] relate -- run the CodeQL queries over all three arms" \
    "$PY" -m static_analysis.cli relate "$I"

  run_section "$REPORT" "[2/6] show_facts gold --changed -- relational facts gold added" \
    "$PY" -m static_analysis.scripts.show_facts "$I" --arm gold --changed

  run_section "$REPORT" "[3/6] show_facts candidate --changed -- relational facts the candidate added" \
    "$PY" -m static_analysis.scripts.show_facts "$I" --arm candidate --changed

  run_section "$REPORT" "[4/6] relations -- how the two changed symbols relate, in base" \
    "$PY" -m static_analysis.cli relations "$I"

  run_section "$REPORT" "[5/6] diff -- LibCST and CodeQL deltas, merged" \
    "$PY" -m static_analysis.cli diff "$I"

  run_section "$REPORT" "[6/6] summarized_rep3 -- changed lines and CST nodes per arm" \
    "$PY" static_analysis/libcst/summarized_rep3.py "$I"

  failed=$(grep -c "THIS COMMAND FAILED" "$REPORT")
  if [ "$failed" -gt 0 ]; then
    echo "   -> $REPORT   ($failed of 6 commands FAILED -- grep 'THIS COMMAND FAILED')"
  else
    echo "   -> $REPORT   (6/6 ok)"
  fi
done

echo ""
echo "reports:"
ls -la outputs/report-*.txt 2>/dev/null
