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
        (src / 'index.rst').write_text('Index\n=====\n\n.. include:: first.inc\n   :literal:\n\n.. literalinclude:: second.inc\n   :language: none\n', encoding='utf-8')
        (src / 'first.inc').write_text('*keep stars*\n', encoding='utf-8')
        (src / 'second.inc').write_text('**keep double stars**\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.build()
        tree = app.env.get_doctree('index')
        observe('literal_blocks', [node.astext().strip() for node in tree.findall(nodes.literal_block)])


case('literal_inclusion_modes', lambda: run())
