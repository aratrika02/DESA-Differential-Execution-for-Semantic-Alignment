from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''Example
=======

.. literalinclude:: example.xml
   :end-before: </group>
   :append:     </group>
'''

def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        xml = '    <group>\n      <item/>\n    </group>\n    <other/>\n'
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('example.xml', xml), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block = next(app.env.get_doctree('index').findall(nodes.literal_block))
        lines = block.astext().splitlines()
        observe('selected_lines', lines[:-1])
        return lines[-1]

case('closing_tag', lambda: run())