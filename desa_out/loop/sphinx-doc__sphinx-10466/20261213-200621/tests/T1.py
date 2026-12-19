from desa_obs import case, observe
import os
from pathlib import Path
import tempfile

os.environ['SOURCE_DATE_EPOCH'] = '0'
from sphinx.application import Sphinx


def build():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text("project = 'dup'\nmaster_doc = 'index'\n", encoding='utf-8')
        (src / 'index.rst').write_text(
            'Index\n=====\n\n.. toctree::\n\n   Type <doc1>\n   Type <doc2>\n\n'
            '=====  =====\nType   Type\n=====  =====\nType   Type\n=====  =====\n',
            encoding='utf-8')
        (src / 'doc1.rst').write_text(
            'Doc1\n====\n\n.. toctree::\n\n   Type <doc3>\n   Type <doc4>\n', encoding='utf-8')
        for name in ('doc2', 'doc3', 'doc4'):
            (src / (name + '.rst')).write_text(f'{name}\n====\n\nSome text.\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        counts = []
        for name in ('index', 'doc1'):
            pot = (out / (name + '.pot')).read_text(encoding='utf-8')
            entries = [b.splitlines() for b in pot.split('\n\n') if 'msgid "Type"' in b.splitlines()]
            counts.append(len(entries))
            refs = []
            for entry in entries:
                for line in entry:
                    if line.startswith('#:'):
                        for ref in line[2:].split():
                            path, lineno = ref.rsplit(':', 1)
                            refs.append(Path(os.path.relpath(out / path, src)).as_posix() + ':' + lineno)
            observe(name + '_refs', sorted(refs))
        observe('type_entry_counts', counts)


case('build_gettext', lambda: build())