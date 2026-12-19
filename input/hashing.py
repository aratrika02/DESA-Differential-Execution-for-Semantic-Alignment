"""Content fingerprint of a source tree.

The fingerprint answers one question: "is this tree byte-for-byte the code I
think it is?"  We use it to prove the three arms really are three different
trees.

WHY NOT JUST USE THE GIT COMMIT SHA
-----------------------------------
Because two of the three arms have a patch applied on top of the commit, and
we want a single identifier that covers the *working tree*, patch included.

WHY THE HASH COVERS MORE THAN WE ANALYSE
----------------------------------------
`hash_extensions` in the profile is deliberately wider than the files we hand
to the analysers.  If a gold patch touches only a `.pyi` stub and the
fingerprint covered only `.py`, base and gold would fingerprint identically and
the layer would conclude the patch failed to apply.  It would fail silently,
which is the worst kind of failure.

DETERMINISM
-----------
Same tree in, same fingerprint out -- on any machine, in any folder.  So:
  * paths are repo-relative and POSIX-style (no C:\\ vs / differences)
  * files are sorted by that relative path
  * the encoding below is explicit, not `repr()` of a Python object
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .models import Profile
from .profile import iter_files


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tree_entries(root: Path, profile: Profile) -> list[tuple[str, str]]:
    """[(relative_path, sha256_of_contents), ...] sorted by path."""
    root = Path(root)
    files = iter_files(root, profile.hash_extensions, profile.skip_dirs)
    return [(p.relative_to(root).as_posix(), sha256_file(p)) for p in files]


def analysis_source_hash(root: Path, profile: Profile) -> tuple[str, int]:
    """Fingerprint the tree.  Returns (hex digest, file count).

    Encoding is explicit so the result never depends on a Python repr:

        <relative path>\\0<file sha256>\\n
    """
    entries = tree_entries(root, profile)
    digest = hashlib.sha256()
    for relative_path, file_hash in entries:
        digest.update(relative_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_hash.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), len(entries)


def diff_trees(root_a: Path, root_b: Path, profile: Profile) -> dict[str, list[str]]:
    """Which files differ between two trees.  For debugging a failed check."""
    a = dict(tree_entries(root_a, profile))
    b = dict(tree_entries(root_b, profile))
    return {
        "only_in_a": sorted(set(a) - set(b)),
        "only_in_b": sorted(set(b) - set(a)),
        "content_differs": sorted(k for k in set(a) & set(b) if a[k] != b[k]),
    }
