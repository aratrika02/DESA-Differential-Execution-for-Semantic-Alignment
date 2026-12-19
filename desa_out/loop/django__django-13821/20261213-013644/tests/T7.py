from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import os
import re
import django

def has_sqlite_note():
    root = os.path.dirname(os.path.dirname(os.path.abspath(django.__file__)))
    with open(os.path.join(root, 'docs', 'releases', '3.2.txt'), encoding='utf-8') as source:
        paragraphs = re.split(r'\n[ \t]*\n', source.read())
    floor = re.compile(r'(?<![\d.])3\.9(?:\.0)?(?!\d|\.\d)')
    return any('sqlite' in paragraph.lower() and floor.search(paragraph) for paragraph in paragraphs)

case('release_note_mentions_sqlite_floor', lambda: has_sqlite_note())
