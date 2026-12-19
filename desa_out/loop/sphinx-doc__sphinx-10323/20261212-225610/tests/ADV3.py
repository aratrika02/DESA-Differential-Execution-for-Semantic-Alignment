from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''.. literalinclude:: ex.txt
   :prepend: ____<a>
   :append: ____</a>
   :dedent: 4
   :lineno-start: 10
   :emphasize-lines: 2, 9
'''
SRC = '    x\n      y\n'

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('ex.txt', SRC), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block, = app.env.get_doctree('index').findall(nodes.literal_block)
        lines = block.astext().splitlines()
        observe('first', lines[0])
        observe('last', lines[-1])
        observe('body', lines[1:-1])
        observe('linenos', bool(block.get('linenos')))
        observe('linenostart', block['highlight_args'].get('linenostart'))

case('dedent_with_linenos', build)
