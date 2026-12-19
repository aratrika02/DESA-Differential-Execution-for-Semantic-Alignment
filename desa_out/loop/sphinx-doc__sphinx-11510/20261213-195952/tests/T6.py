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
        (src / 'nested').mkdir(parents=True)
        (src / 'shared').mkdir()
        (src / 'conf.py').write_text('', encoding='utf-8')
        (src / 'index.rst').write_text('Index\n=====\n\n.. toctree::\n\n   nested/page\n', encoding='utf-8')
        (src / 'nested' / 'page.rst').write_text('Page\n====\n\nBefore.\n\n.. include:: piece.inc\n\n.. include:: /shared/piece.inc\n\nAfter.\n', encoding='utf-8')
        (src / 'nested' / 'piece.inc').write_text('*Relative* text.\n', encoding='utf-8')
        (src / 'shared' / 'piece.inc').write_text('*Rooted* text.\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.build()
        tree = app.env.get_doctree('nested/page')
        observe('paragraphs', [node.astext() for node in tree.findall(nodes.paragraph)])
        observe('emphasis', [node.astext() for node in tree.findall(nodes.emphasis)])


case('include_path_forms', lambda: run())
