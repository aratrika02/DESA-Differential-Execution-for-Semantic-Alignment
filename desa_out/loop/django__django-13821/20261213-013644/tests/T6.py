from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import os
import re
import django

def read_overview():
    root = os.path.dirname(os.path.dirname(os.path.abspath(django.__file__)))
    with open(os.path.join(root, 'docs', 'ref', 'databases.txt'), encoding='utf-8') as source:
        text = source.read()
    overview = text.split('SQLite notes', 1)[-1].split('.. _sqlite-json1:', 1)[0]
    observe('sqlite_overview', ' '.join(overview.split()))
    observe('new_floor_in_overview', bool(re.search(r'(?<![\d.])3\.9(?:\.0)?(?!\d|\.\d)', overview)))

case('read_sqlite_overview', lambda: read_overview())
