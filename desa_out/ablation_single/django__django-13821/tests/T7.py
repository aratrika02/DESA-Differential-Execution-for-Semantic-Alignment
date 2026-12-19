from desa_obs import case, observe
from pathlib import Path
import re

import django


def has_release_note():
    root = Path(django.__file__).resolve().parent.parent
    text = (root / 'docs' / 'releases' / '3.2.txt').read_text(encoding='utf-8')
    return any(
        re.search(r'\bsqlite\b', paragraph, re.I)
        and re.search(r'\b3\.9(?:\.0)?\b(?!\.\d)', paragraph)
        for paragraph in re.split(r'\n[ \t]*\n', text)
    )


case('release_note_names_sqlite_floor', lambda: has_release_note())
