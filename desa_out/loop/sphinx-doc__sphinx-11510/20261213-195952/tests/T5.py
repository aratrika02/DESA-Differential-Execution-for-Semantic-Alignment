from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from docutils import nodes
from sphinx.application import Sphinx


def run():
    original = 'Index\n=====\n\n&REPLACE_ME;\n'
    seen = []

    def replace(app, docname, source):
        if docname == 'index':
            seen.append(isinstance(source, list) and source == [original])
            source[0] = source[0].replace('&REPLACE_ME;', 'REPLACED')

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text('', encoding='utf-8')
        (src / 'index.rst').write_text(original, encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'html', status=None, warning=None, freshenv=True)
        app.connect('source-read', replace)
        app.build()
        tree = app.env.get_doctree('index')
        observe('received_original_source', any(seen))
        observe('paragraphs', [node.astext() for node in tree.findall(nodes.paragraph)])


case('top_level_source_read', lambda: run())
