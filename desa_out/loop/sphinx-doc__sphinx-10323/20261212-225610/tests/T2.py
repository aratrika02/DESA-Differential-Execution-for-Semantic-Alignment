from desa_obs import case, observe
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''.. literalinclude:: pom.xml
   :language: xml
   :start-at: <plugin>
   :end-before: </plugin>
   :append:       </plugin>
'''
POM = '      <plugin>\n        <groupId>x</groupId>\n      </plugin>\n'

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('pom.xml', POM), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        app.build()
        block, = app.env.get_doctree('index').findall(nodes.literal_block)
        lines = block.astext().splitlines()
        observe('last', lines[-1])
        observe('body', lines[:-1])

case('xml_append', lambda: build())
