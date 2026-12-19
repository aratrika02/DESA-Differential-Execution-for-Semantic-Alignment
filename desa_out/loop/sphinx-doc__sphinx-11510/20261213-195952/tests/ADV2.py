from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from docutils import nodes
from sphinx.application import Sphinx

CONF = '''
from sphinx.util.docutils import SphinxDirective

class Dep(SphinxDirective):
    has_content = False
    def run(self):
        self.env.note_dependency('outer.inc')
        return []

def replace(app, docname, source):
    source[0] = source[0].replace('&REPLACE_ME;', 'REPLACED')

def setup(app):
    app.add_directive('dep', Dep)
    app.connect('source-read', replace)
'''


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text(CONF, encoding='utf-8')
        (src / 'index.rst').write_text('Index\n=====\n\n.. include:: <isonum.txt>\n\n.. dep::\n\n.. include:: outer.inc\n\nPlain |plusmn| &REPLACE_ME;\n', encoding='utf-8')
        (src / 'outer.inc').write_text('Outer &REPLACE_ME;\n\n.. include:: inner.inc\n', encoding='utf-8')
        (src / 'inner.inc').write_text('Inner &REPLACE_ME;\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'build'), str(root / 'doctrees'), 'dummy', status=None, warning=None, freshenv=True)
        app.build()
        tree = app.env.get_doctree('index')
        texts = [p.astext() for p in tree.findall(nodes.paragraph)]
        observe('outer_text', next((t for t in texts if t.startswith('Outer')), None))
        observe('inner_text', next((t for t in texts if t.startswith('Inner')), None))
        observe('top_text', next((t for t in texts if t.startswith('Plain')), None))
        observe('dep_recorded', any('outer.inc' in str(d) for d in app.env.dependencies['index']))


case('nested_standard_and_dependency', lambda: run())
