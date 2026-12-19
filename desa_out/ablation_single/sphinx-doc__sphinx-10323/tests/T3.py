from desa_obs import case, observe
import os
import tempfile
from io import StringIO
from docutils import nodes
from sphinx.application import Sphinx

INDEX = '''Example
=======

.. literalinclude:: pom.xml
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

def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('pom.xml', POM), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w') as f:
                f.write(text)
        warnings = StringIO()
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=warnings)
        app.build()
        observe('warnings', warnings.getvalue())
        block = next(app.env.get_doctree('index').findall(nodes.literal_block))
        lines = block.astext().splitlines()
        observe('prepended_line', lines[0])
        return lines[1:]

case('dedented_source', lambda: run())