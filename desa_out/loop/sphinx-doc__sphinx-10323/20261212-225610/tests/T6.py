from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''.. literalinclude:: example.php
   :language: php
   :lines: 2
   :prepend: <?php
   :append: ?>
'''

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        files = [('conf.py', "master_doc = 'index'\n"), ('example.php', "echo 'before';\necho 'example';\necho 'after';\n"), ('index.rst', INDEX)]
        for name, text in files:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block, = app.env.get_doctree('index').findall(nodes.literal_block)
        observe('lines', block.astext().splitlines())

case('plain_markers', lambda: build())
