from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''Example
=======

.. literalinclude:: example.php
   :language: php
   :lines: 2
   :prepend: <?php
   :append: ?>
'''

def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        php = 'echo 0;\necho 42;\necho 99;\n'
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('example.php', php), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block = next(app.env.get_doctree('index').findall(nodes.literal_block))
        return block.astext().splitlines()

case('php_lines', lambda: run())