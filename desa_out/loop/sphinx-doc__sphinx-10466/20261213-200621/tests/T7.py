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
        (src / 'conf.py').write_text(
            "master_doc = 'index'\ngettext_compact = 'documentation'\n", encoding='utf-8')
        (src / 'index.rst').write_text(
            'Index\n=====\n\nFirst marker.\n\nSecond marker.\n\n.. toctree::\n\n   guide\n', encoding='utf-8')
        (src / 'guide.rst').write_text('Guide\n=====\n\nGuide marker.\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        observe('pot_files', sorted(p.relative_to(out).as_posix() for p in out.rglob('*.pot')))
        pot = (out / 'documentation.pot').read_text(encoding='utf-8')
        msgids = [line[7:-1] for line in pot.splitlines() if line.startswith('msgid "')]
        observe('index_marker_order', [msg for msg in msgids if msg in ('First marker.', 'Second marker.')])
        observe('msgids', sorted(msgids))


case('compact_gettext_build', lambda: build())