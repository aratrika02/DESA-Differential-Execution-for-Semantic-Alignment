from desa_obs import case, observe
import io
import tempfile
from pathlib import Path

from sphinx.application import Sphinx


def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text("master_doc = 'index'\nsource_suffix = '.rst'\n", encoding='utf-8')
        (src / 'index.rst').write_text('See file-link_.\n\n.. _file-link: other.rst\n', encoding='utf-8')
        (src / 'other.rst').write_text(':orphan:\n\nOther\n=====\n\nTarget text.\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck', status=io.StringIO(), warning=io.StringIO(), freshenv=True)
        app.build()
        report = out / 'output.txt'
        text = report.read_text(encoding='utf-8') if report.exists() else ''
        observe('build_status', app.statuscode)
        observe('target_reported_broken', any('[broken]' in line and 'other.rst' in line for line in text.splitlines()))


case('linkcheck', lambda: run())
