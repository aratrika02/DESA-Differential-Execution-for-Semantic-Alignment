from desa_obs import case, observe
import os
import tempfile
from pathlib import Path

os.environ['SOURCE_DATE_EPOCH'] = '0'
from sphinx.application import Sphinx


def build():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text(
            "master_doc = 'index'\ngettext_additional_targets = ['index']\n", encoding='utf-8')
        (src / 'index.rst').write_text(
            'Index\n=====\n\nBody text.\n\n.. index:: single: Type\n   single: Type\n',
            encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        pot = (out / 'index.pot').read_text(encoding='utf-8')
        entries = [b.splitlines() for b in pot.split('\n\n') if 'msgid "Type"' in b.splitlines()]
        refs = []
        for entry in entries:
            for line in entry:
                if line.startswith('#:'):
                    refs.extend(line[2:].split())
        observe('type_entry_count', len(entries))
        observe('type_ref_count', len(refs))
        observe('type_distinct_ref_count', len(set(refs)))


case('index_entries_build', lambda: build())
