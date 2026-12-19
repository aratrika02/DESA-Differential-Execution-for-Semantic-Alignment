from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from docutils import nodes
from sphinx.application import Sphinx


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text('', encoding='utf-8')
        (src / 'index.rst').write_text('Index\n=====\n\n.. include:: fragment.inc\n   :encoding: latin-1\n   :start-after: BEGIN-FRAGMENT\n   :end-before: END-FRAGMENT\n', encoding='utf-8')
        (src / 'fragment.inc').write_text('Not included above.\n\nBEGIN-FRAGMENT\n\ncafé\n\nEND-FRAGMENT\n\nNot included below.\n', encoding='latin-1')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.build()
        tree = app.env.get_doctree('index')
        observe('included_paragraphs', [node.astext() for node in tree.findall(nodes.paragraph)])


case('encoded_clipped_include', lambda: run())
