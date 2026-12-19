from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''Explicit:

.. literalinclude:: example.py
   :lines: 2-4
   :dedent: 2

Automatic:

.. literalinclude:: example.py
   :lines: 2-4
   :dedent:
'''
SOURCE = 'class Example:\n    def baz():\n        pass\n\n# outside the selection\n'

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('example.py', SOURCE), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        explicit, automatic = app.env.get_doctree('index').findall(nodes.literal_block)
        observe('explicit', explicit.astext().splitlines())
        observe('automatic', automatic.astext().splitlines())

case('selection_without_added_lines', lambda: build())
