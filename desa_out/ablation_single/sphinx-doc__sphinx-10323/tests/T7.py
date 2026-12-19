from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''Example
=======

.. literalinclude:: example.py
   :lines: 2-4
   :dedent: 2

.. literalinclude:: example.py
   :lines: 2-4
   :dedent:
'''

def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        code = 'class Bar:\n    def baz():\n        pass\n\n'
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('example.py', code), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        explicit, automatic = app.env.get_doctree('index').findall(nodes.literal_block)
        observe('explicit_dedent', explicit.astext().splitlines())
        return automatic.astext().splitlines()

case('automatic_dedent', lambda: run())