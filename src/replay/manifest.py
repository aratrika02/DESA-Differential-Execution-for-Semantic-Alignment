"""Frozen manifest of the stored artifacts the report replay reads (sha256 per file), and its check.

    python -m src.replay.manifest --write     # once, after a full replay; the file is committed
    python -m src.replay.manifest             # check the working tree against it

`python -m src.evaluate --config config/cpu.yaml` checks the manifest before the replay and stops (fail closed) if
any listed file is missing or changed: a number recomputed from altered evidence is not reported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from src.replay.common import LOG, ROOT

MANIFEST = "experiments/artifacts_manifest.json"


def verify(root: Path = ROOT, manifest: Path | None = None) -> dict:
    m = json.loads((manifest or root / MANIFEST).read_text(encoding="utf-8"))
    missing, changed = [], []
    for rel, sha in m["files"].items():
        p = root / rel
        if not p.exists():
            missing.append(rel)
        elif hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            changed.append(rel)
    return {"files": len(m["files"]), "missing": missing, "changed": changed, "ok": not missing and not changed}


def write() -> None:
    from src.replay import report
    report.compute()
    files = dict(sorted(LOG.files.items()))
    doc = {"schema": "sdsl-artifacts-manifest/0.1", "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "note": "every stored file the report replay reads, with its sha256", "files": files}
    (ROOT / MANIFEST).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"{len(files)} files -> {MANIFEST}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    if a.write:
        write()
        return
    r = verify()
    print(f"{r['files']} files; missing {len(r['missing'])}; changed {len(r['changed'])}")
    for k in ("missing", "changed"):
        for f in r[k][:20]:
            print(f"  {k}: {f}")
    if not r["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
