from desa_obs import case, observe
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from sphinx.application import Sphinx


def replace(app, docname, source):
    source[0] = source[0].replace('&REPLACE_ME;', 'REPLACED')


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text('', encoding='utf-8')
        (src / 'index.rst').write_text('This is a test\n==============\n\n.. include:: something-to-include.inc\n\n&REPLACE_ME;\n', encoding='utf-8')
        (src / 'something-to-include.inc').write_text('Testing\n=======\n\n&REPLACE_ME;\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.connect('source-read', replace)
        app.build()
        html = (root / 'build' / 'index.html').read_text(encoding='utf-8')
        observe('leftover_markers', html.count('REPLACE_ME'))
        observe('replacement_paragraphs', len(re.findall(r'<p\b[^>]*>\s*REPLACED\s*</p>', html)))


case('include_without_source_suffix', lambda: run())
