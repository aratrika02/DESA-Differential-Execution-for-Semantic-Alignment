from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''Example
=======

.. literalinclude:: example.txt
   :prepend: BEGIN
   :append: END
   :dedent:
'''

def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('example.txt', '    alpha\n      beta\n'), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block = next(app.env.get_doctree('index').findall(nodes.literal_block))
        lines = block.astext().splitlines()
        observe('added_lines', [lines[0], lines[-1]])
        return lines[1:-1]

case('source_lines', lambda: run())