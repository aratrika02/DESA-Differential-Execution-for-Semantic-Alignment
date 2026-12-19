"""Check whether each sampled candidate patch applies to its base commit.

Uses the same rule as input/git_ops.apply_patch: strict `git apply`, then one retry
with `--recount` (no fuzz). For each instance, the base commit is exported from the
bare clone in cache/repos/ into a temporary folder (outside the repo), the patch is
checked with `git apply --check`, and the folder is deleted. Nothing in cache/,
work/ or the bare clones is modified.

Writes apply_check.csv (rows are merged, so it can be run in chunks).

    python experiment-1/exp_population/check_apply.py              # all of sample.txt
    python experiment-1/exp_population/check_apply.py ID [ID ...]  # selected IDs
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOGS = ROOT / "cache" / "20241029_OpenHands-CodeAct-2.1-sonnet-20241022" / "logs"
REPOS = ROOT / "cache" / "repos"
DATASET = ROOT / "cache" / "dataset" / "swe_bench_verified.jsonl"
OUT = HERE / "apply_check.csv"
COLS = ["instance_id", "result", "method", "base_commit", "error"]


def git_apply_check(folder: Path, patch: Path, extra: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "apply", "--check", "--whitespace=nowarn", *extra, str(patch)],
                          cwd=folder, capture_output=True, text=True)


def check(iid: str, base: str, repo: str) -> dict:
    patch = LOGS / iid / "patch.diff"
    rec = {"instance_id": iid, "base_commit": base, "method": "", "error": ""}
    if not patch.exists():
        return {**rec, "result": "no_patch"}
    bare = REPOS / f"{repo}.git"
    if not bare.exists():
        return {**rec, "result": "no_repo", "error": f"missing {bare}"}
    folder = Path(tempfile.mkdtemp(prefix=f"sdsl_apply_{iid}_"))
    try:
        archive = subprocess.Popen(["git", f"--git-dir={bare}", "archive", base],
                                   stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", str(folder)], stdin=archive.stdout, check=True)
        archive.stdout.close()
        if archive.wait() != 0:
            return {**rec, "result": "no_commit", "error": f"git archive {base} failed"}
        strict = git_apply_check(folder, patch, [])
        if strict.returncode == 0:
            return {**rec, "result": "applies", "method": "strict"}
        recount = git_apply_check(folder, patch, ["--recount"])
        if recount.returncode == 0:
            return {**rec, "result": "applies", "method": "recount"}
        err = (recount.stderr or strict.stderr).strip().replace("\n", " | ")
        return {**rec, "result": "fails", "error": err[:500]}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> int:
    ids = sys.argv[1:] or [l.strip() for l in (HERE / "sample.txt").open() if l.strip()]
    meta = {}
    for line in DATASET.open(encoding="utf-8"):
        d = json.loads(line)
        meta[d["instance_id"]] = (d["base_commit"], d["repo"].replace("/", "__"))
    done = {}
    if OUT.exists():
        with OUT.open(encoding="utf-8") as handle:
            done = {r["instance_id"]: r for r in csv.DictReader(handle)}
    for iid in ids:
        base, repo = meta[iid]
        rec = check(iid, base, repo)
        done[iid] = rec
        print(f"{iid:34} {rec['result']:9} {rec['method']:8} {rec['error'][:120]}", flush=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLS)
        writer.writeheader()
        writer.writerows(done[i] for i in sorted(done))
    print(f"wrote {len(done)} row(s) -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
