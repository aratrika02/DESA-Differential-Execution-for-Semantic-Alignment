from desa_obs import case, observe
import io
import os
import tempfile
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''.. literalinclude:: pom.xml
   :language: xml
   :start-at: <groupId>com.github.ekryd.sortpom</groupId>
   :end-before: </plugin>
   :prepend: _____</plugin>
   :dedent: 5
'''
POM = '''      <plugin>
        <groupId>com.github.ekryd.sortpom</groupId>
        <artifactId>sortpom-maven-plugin</artifactId>
      </plugin>
'''

def build():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('pom.xml', POM), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(text)
        warnings = io.StringIO()
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=warnings)
        app.build()
        block, = app.env.get_doctree('index').findall(nodes.literal_block)
        lines = block.astext().splitlines()
        observe('first', lines[0])
        observe('body', lines[1:])
        observe('dedent_warning', 'non-whitespace stripped by dedent' in warnings.getvalue())

case('dedent_prepend', lambda: build())
