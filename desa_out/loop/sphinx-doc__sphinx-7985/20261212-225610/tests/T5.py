from desa_obs import case, observe
import io
import tempfile
from pathlib import Path

from sphinx.application import Sphinx


def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        (src / 'sub').mkdir(parents=True)
        (src / 'conf.py').write_text("master_doc = 'index'\nsource_suffix = '.rst'\n", encoding='utf-8')
        link = 'See file-link_.\n\n.. _file-link: other.rst\n'
        (src / 'index.rst').write_text(link, encoding='utf-8')
        (src / 'sub' / 'page.rst').write_text(':orphan:\n\n' + link, encoding='utf-8')
        (src / 'sub' / 'other.rst').write_text(':orphan:\n\nOther\n=====\n\nTarget text.\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck', status=io.StringIO(), warning=io.StringIO(), freshenv=True)
        app.build()
        report = out / 'output.txt'
        text = report.read_text(encoding='utf-8') if report.exists() else ''
        sources = {line.split(':', 1)[0].replace(chr(92), '/') for line in text.splitlines() if '[broken] other.rst' in line}
        observe('broken_sources', sorted(sources))


case('linkcheck', lambda: run())
