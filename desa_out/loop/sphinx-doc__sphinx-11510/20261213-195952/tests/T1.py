from desa_obs import case, observe
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from sphinx.application import Sphinx


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text("import os, sys\nsys.path.insert(0, os.path.abspath('.'))\nextensions = ['my-extension']\n", encoding='utf-8')
        (src / 'my-extension.py').write_text("def replace(app, docname, source):\n    source[0] = source[0].replace('&REPLACE_ME;', 'REPLACED')\n\ndef setup(app):\n    app.connect('source-read', replace)\n    return dict(version='1.0', parallel_read_safe=True, parallel_write_safe=True)\n", encoding='utf-8')
        (src / 'index.rst').write_text('This is a test\n==============\n\n.. include:: something-to-include.rst\n\n&REPLACE_ME;\n', encoding='utf-8')
        (src / 'something-to-include.rst').write_text('Testing\n=======\n\n&REPLACE_ME;\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.build()
        html = (root / 'build' / 'index.html').read_text(encoding='utf-8')
        observe('leftover_markers', html.count('REPLACE_ME'))
        observe('replacement_paragraphs', len(re.findall(r'<p\b[^>]*>\s*REPLACED\s*</p>', html)))


case('reported_html_build', lambda: run())
