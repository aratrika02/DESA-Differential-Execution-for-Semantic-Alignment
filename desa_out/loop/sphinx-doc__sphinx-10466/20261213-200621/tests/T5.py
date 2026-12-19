from desa_obs import case, observe
import os
from pathlib import Path
import re
import tempfile

os.environ['SOURCE_DATE_EPOCH'] = '0'
from sphinx.application import Sphinx


def build():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text(
            "master_doc = 'index'\ngettext_location = False\ngettext_uuid = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Index\n=====\n\nType\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        pot = (out / 'index.pot').read_text(encoding='utf-8')
        lines = next(b.splitlines() for b in pot.split('\n\n') if 'msgid "Type"' in b.splitlines())
        observe('has_source_reference', any(re.match(r'^#:\s+.*\.rst:\d+(?:\s|$)', line) for line in lines))
        observe('has_uuid_comment', any(re.fullmatch(r'#(?::)?\s+[0-9a-fA-F-]{32,36}', line) for line in lines))


case('build_without_locations', lambda: build())