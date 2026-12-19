from desa_obs import case, observe
import os
import tempfile
from sphinx.application import Sphinx
from sphinx.directives.code import LiteralIncludeReader

def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'src')
        os.makedirs(src)
        for name, text in [('conf.py', "master_doc = 'index'\n"), ('index.rst', 'Example\n=======\n'), ('example.xml', '        <groupId>x</groupId>\n')]:
            with open(os.path.join(src, name), 'w') as f:
                f.write(text)
        app = Sphinx(src, src, os.path.join(tmp, 'out'), os.path.join(tmp, 'doctrees'), 'text', status=None, warning=None)
        options = {'prepend': '      <plugin>', 'append': '      </plugin>'}
        reader = LiteralIncludeReader(os.path.join(src, 'example.xml'), options, app.config)
        content, count = reader.read()
        observe('line_count', count)
        return content.splitlines()

case('reader_lines', lambda: run())