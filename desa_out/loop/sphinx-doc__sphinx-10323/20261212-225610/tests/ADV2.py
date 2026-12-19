from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''.. literalinclude:: ex.txt
   :prepend: _____<x>
   :append: _____</x>
   :dedent: 4
   :emphasize-lines: 2
   :caption: Cap
'''
SRC = '    a\n      b\n    c\n'

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('ex.txt', SRC), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        doctree = app.env.get_doctree('index')
        block, = doctree.findall(nodes.literal_block)
        lines = block.astext().splitlines()
        observe('first', lines[0])
        observe('last', lines[-1])
        observe('body', lines[1:-1])
        caps = [c.astext() for c in doctree.findall(nodes.caption)]
        observe('caption', caps[0] if caps else None)
        observe('hl_lines', list(block['highlight_args'].get('hl_lines', [])))

case('dedent_with_extras', build)
