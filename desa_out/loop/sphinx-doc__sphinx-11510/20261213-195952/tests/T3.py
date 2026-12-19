from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from docutils import nodes
from sphinx.application import Sphinx


def replace(app, docname, source):
    source[0] = source[0].replace('&REPLACE_ME;', 'REPLACED')


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text('', encoding='utf-8')
        (src / 'index.rst').write_text('Index\n=====\n\n.. include:: example.inc\n', encoding='utf-8')
        (src / 'example.inc').write_text('Example::\n\n   &REPLACE_ME;\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.connect('source-read', replace)
        app.build()
        tree = app.env.get_doctree('index')
        observe('literal_block_text', [node.astext().strip() for node in tree.findall(nodes.literal_block)])


case('included_rst_literal_block', lambda: run())
