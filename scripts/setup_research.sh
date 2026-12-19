#!/usr/bin/env bash
# One-time setup for RE-RUNNING the research pipeline (DESA on a SWE-bench Verified instance). Not needed for the
# CPU reproduction gate. Needs network, git, Python 3.12, an OpenRouter API key and a Modal login.
#   bash scripts/setup_research.sh [owner/repo ...]     # default: the three repositories used in the report
set -euo pipefail
cd "$(dirname "$0")/.."
python3.12 -m venv .venv-research
.venv-research/bin/pip install -r requirements-research.lock
# Bare mirrors that fault_localization.prepare_base checks out at each instance's base commit (cache/repos/, ~2 GB
# for these three). The SWE-bench Verified dataset (cache/dataset/) and the candidate patches
# (cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/logs/<id>/patch.diff, 293 instances) are already included.
mkdir -p cache/repos
for r in "${@:-django/django sphinx-doc/sphinx pydata/xarray}"; do
  for repo in $r; do
    d="cache/repos/${repo/\//__}.git"
    [ -d "$d" ] || git clone --bare "https://github.com/$repo.git" "$d"
  done
done
.venv-research/bin/modal token new || true   # skip if already logged in
echo "Done. Next: source .venv-research/bin/activate; export OPENROUTER_API_KEY=...; bash desa/run_full.sh <instance_id>"
