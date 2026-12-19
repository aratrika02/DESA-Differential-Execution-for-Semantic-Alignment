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
        (src / 'conf.py').write_text("master_doc = 'index'\nsource_suffix = '.rst'\nexclude_patterns = ['_build']\nlinkcheck_ignore = [r'https://lkfqhlkghflkhs']\n", encoding='utf-8')
        (src / 'index.rst').write_text('broken external-link_\nbroken local-link_\n\n.. _external-link: https://lkfqhlkghflkhs\n.. _local-link: doesntexist\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck', status=io.StringIO(), warning=io.StringIO(), freshenv=True)
        app.build()
        observe('text_report', (out / 'output.txt').read_text(encoding='utf-8'))


case('linkcheck', lambda: run())
