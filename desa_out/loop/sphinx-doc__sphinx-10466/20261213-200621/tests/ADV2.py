from desa_obs import case, observe
import os
import tempfile
from pathlib import Path

os.environ['SOURCE_DATE_EPOCH'] = '0'
from sphinx.application import Sphinx


def refs_of(out):
    pot = (out / 'index.pot').read_text(encoding='utf-8')
    entries = [b.splitlines() for b in pot.split('\n\n') if 'msgid "Type"' in b.splitlines()]
    refs = []
    for entry in entries:
        for line in entry:
            if line.startswith('#:'):
                refs.extend(line[2:].split())
    return len(entries), refs


def build():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text(
            "master_doc = 'index'\ngettext_uuid = True\n", encoding='utf-8')
        (src / 'index.rst').write_text(
            'Index\n=====\n\n.. toctree::\n\n   Type <doc1>\n   Type <doc2>\n',
            encoding='utf-8')
        for name in ('doc1', 'doc2'):
            (src / (name + '.rst')).write_text(
                '%s\n%s\n\nSome text.\n' % (name, '=' * len(name)), encoding='utf-8')
        doctrees = str(root / 'doctrees')
        out1, out2 = root / 'out1', root / 'out2'
        app = Sphinx(str(src), str(src), str(out1), doctrees, 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        _, refs1 = refs_of(out1)
        observe('first_ref_count', len(refs1))
        app = Sphinx(str(src), str(src), str(out2), doctrees, 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        n2, refs2 = refs_of(out2)
        observe('second_entry_count', n2)
        observe('second_ref_count', len(refs2))
        observe('second_distinct_ref_count', len(set(refs2)))


case('rebuild_with_uuid', lambda: build())
