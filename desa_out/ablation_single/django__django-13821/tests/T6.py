from desa_obs import case, observe
from pathlib import Path
import re

import django


def read_sqlite_notes():
    root = Path(django.__file__).resolve().parent.parent
    text = (root / 'docs' / 'ref' / 'databases.txt').read_text(encoding='utf-8')
    notes = text.split('\nEnabling JSON1 extension on SQLite\n', 1)[0]
    observe('old_support_statement', 'Django supports SQLite 3.8.3 and later.' in ' '.join(text.split()))
    return any(
        re.search(r'\bsqlite\b', paragraph, re.I)
        and re.search(r'\b3\.9(?:\.0)?\b(?!\.\d)', paragraph)
        for paragraph in re.split(r'\n[ \t]*\n', notes)
    )


case('new_floor_in_sqlite_notes', lambda: read_sqlite_notes())
