#!/usr/bin/env bash
# One-time setup for RE-RUNNING the research pipeline (DESA on a SWE-bench Verified instance). Not needed for the
# CPU reproduction gate. Needs network, git, Python 3.12, an OpenRouter API key and a Modal account.
#   bash scripts/setup_research.sh [owner/repo ...]     # default: the three repositories used in the report
# Set PYTHON to another Python 3.12 interpreter if `python3.12` is not on your PATH.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3.12}"

# 1. Research environment (LLM client, Modal, datasets, ...)
[ -d .venv-research ] || "$PY" -m venv .venv-research
.venv-research/bin/pip install -r requirements-research.lock

# 2. SWE-bench Verified, cached once without its hidden tests (cache/dataset/swe_bench_verified.jsonl)
if [ ! -s cache/dataset/swe_bench_verified.jsonl ]; then
  .venv-research/bin/python -m input.scripts.cache_dataset
fi

# 3. Bare mirrors that fault_localization.prepare_base checks out at each instance's base commit (cache/repos/;
#    about 2 GB for the three defaults). Candidate patches are already in
#    cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/logs/<id>/patch.diff (293 instances).
mkdir -p cache/repos
repos=("$@"); [ ${#repos[@]} -gt 0 ] || repos=(django/django sphinx-doc/sphinx pydata/xarray)
for repo in "${repos[@]}"; do
  d="cache/repos/${repo/\//__}.git"
  [ -d "$d" ] || git clone --bare "https://github.com/$repo.git" "$d"
done

# 4. Modal (sandboxes built from the SWE-bench images): opens a browser to create a token; skip if logged in
.venv-research/bin/modal token new || true

cat <<'MSG'
Done. Optional: Benzi for the code-analysis agent's call-graph / data-flow tools (README, "Benzi").
Next:
  source .venv-research/bin/activate
  export OPENROUTER_API_KEY=...
  bash desa/run_full.sh <instance_id>
MSG
