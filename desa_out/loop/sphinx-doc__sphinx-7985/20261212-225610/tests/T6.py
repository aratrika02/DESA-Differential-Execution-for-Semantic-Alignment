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
        (src / 'index.rst').write_text('Contact mail-link_.\n\nSee ftp-link_.\n\n.. _mail-link: mailto:someone@example.com\n.. _ftp-link: ftp://example.invalid/file\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck', status=io.StringIO(), warning=io.StringIO(), freshenv=True)
        app.build()
        report = out / 'output.txt'
        lines = report.read_text(encoding='utf-8').splitlines() if report.exists() else []
        uris = ['mailto:someone@example.com', 'ftp://example.invalid/file']
        observe('build_status', app.statuscode)
        observe('nonlocal_uris_reported_broken', [uri for uri in uris if any('[broken]' in line and uri in line for line in lines)])


case('linkcheck', lambda: run())
