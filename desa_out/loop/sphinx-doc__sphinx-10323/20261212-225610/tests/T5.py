from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''.. literalinclude:: example.py
   :prepend: # begin
   :append: # end
   :dedent:
'''

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        files = [('conf.py', "master_doc = 'index'\n"), ('example.py', '    def baz():\n        pass\n'), ('index.rst', INDEX)]
        for name, text in files:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block, = app.env.get_doctree('index').findall(nodes.literal_block)
        lines = block.astext().splitlines()
        observe('body', lines[1:-1])
        observe('added_lines', [lines[0], lines[-1]])

case('automatic_dedent', lambda: build())
