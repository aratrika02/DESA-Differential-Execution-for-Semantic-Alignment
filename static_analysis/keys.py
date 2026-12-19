"""Cache keys.

WHY THE PROFILE IS IN THE KEY
----------------------------
Seen for real on astropy__astropy-14995.  The profile gained "examples" in
skip_dirs, and the tree fingerprint moved from 1034 files to 1023.  Nothing
was broken -- but two runs stopped being comparable, silently.

If the cache key had been tree_hash alone, the second run would have reused
results computed under the old profile, and you would be comparing evidence
gathered under two different definitions of "the tree".

So a cache entry is only valid for a specific (tree, profile, tool, query).
Change any one and the entry is a miss.

TWO LEVELS FOR CODEQL
---------------------
Building a CodeQL database for Django takes minutes; running a query takes
seconds.  Editing calls.ql must NOT rebuild the database.  So:

    database key = tree + profile + cli version + extractor version
    query key    = database key + query pack + seeds

That split is the main advantage of CodeQL's design, and it is easy to throw
away by keying both the same way.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def profile_hash(profile: Any) -> str:
    """Fingerprint the settings that decide what gets analysed.

    Accepts an input-layer Profile or a plain dict.  Only fields that change
    what is read are included -- `notes` is documentation and must not
    invalidate a cache.
    """
    data = profile if isinstance(profile, dict) else profile.model_dump(mode="json")
    relevant = {
        "repo": data.get("repo"),
        "package_roots": sorted(data.get("package_roots", [])),
        "hash_extensions": sorted(data.get("hash_extensions", [])),
        "opaque_extensions": sorted(data.get("opaque_extensions", [])),
        "skip_dirs": sorted(data.get("skip_dirs", [])),
        "public_api_policy": data.get("public_api_policy", {}),
    }
    canonical = json.dumps(relevant, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def evidence_key(
    tree_hash: str,
    profile: Any,
    tool: str,
    tool_version: str,
    query_version: str | None = None,
) -> str:
    """Key for one analyser's output on one arm."""
    parts = [tree_hash, profile_hash(profile), tool, tool_version, query_version or "-"]
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"{tool}-{digest[:16]}"


def database_key(tree_hash: str, profile: Any, cli_version: str, extractor_version: str) -> str:
    """Key for a CodeQL database.  Deliberately EXCLUDES query version."""
    parts = [tree_hash, profile_hash(profile), cli_version, extractor_version]
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"db-{digest[:16]}"


def query_key(db_key: str, query_pack_hash: str, seeds: list[str]) -> str:
    """Key for one query's results against one database."""
    seed_digest = hashlib.sha256("|".join(sorted(seeds)).encode("utf-8")).hexdigest()[:12]
    parts = [db_key, query_pack_hash, seed_digest]
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"q-{digest[:16]}"


def file_pack_hash(paths: list[Path]) -> str:
    """Fingerprint a set of files -- e.g. the .ql query pack."""
    digest = hashlib.sha256()
    for path in sorted(Path(p) for p in paths):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()[:16]
