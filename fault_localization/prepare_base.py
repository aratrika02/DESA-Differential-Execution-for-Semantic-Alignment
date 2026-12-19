"""Base-commit checkouts for fault localization (2026-12-12): work/<id>/base as a git worktree of the local
clone cache/repos/<owner>__<repo>.git at the dataset's base_commit (no network). Skips existing checkouts.
Same layout as input/cli.py prepare (which also builds gold/candidate arms and needs the OpenHands logs).

  python -m fault_localization.prepare_base --ids ID ...
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--dataset", default="cache/dataset/swe_bench_verified.jsonl")
    a = ap.parse_args(argv)
    rows = {}
    with open(ROOT / a.dataset, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["instance_id"] in a.ids:
                rows[r["instance_id"]] = r
    bad = 0
    for iid in a.ids:
        dest = ROOT / "work" / iid / "base"
        if dest.is_dir():
            print(f"{iid}: exists")
            continue
        r = rows.get(iid)
        if r is None:
            print(f"{iid}: not in dataset")
            bad += 1
            continue
        repo = ROOT / "cache" / "repos" / (r["repo"].replace("/", "__") + ".git")
        dest.parent.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["git", "-C", str(repo), "worktree", "add", "--detach", str(dest), r["base_commit"]],
                           capture_output=True, text=True)
        head = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        ok = p.returncode == 0 and head == r["base_commit"]
        bad += not ok
        print(f"{iid}: {'ok' if ok else 'FAILED'} {head[:12]}" + ("" if ok else f"\n{p.stderr[-500:]}"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
