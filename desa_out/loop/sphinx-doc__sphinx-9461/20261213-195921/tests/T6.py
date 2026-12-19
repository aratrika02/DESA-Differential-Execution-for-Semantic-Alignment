from desa_obs import case, observe
import os
import re
import tempfile
from sphinx.cmd.build import build_main

TARGET = '''
class BaseClass:
    @classmethod
    @property
    def baseclass_class_property(cls):
        """Some class property."""
        return 'class property'
'''
INDEX = '.. autoclass:: target.BaseClass\n   :members:\n   :undoc-members:\n'
CONF = "import os, sys\nsys.path.insert(0, os.path.abspath('.'))\nextensions = ['sphinx.ext.autodoc']\nmaster_doc = 'index'\nproject = 'demo'\n"

def render():
    with tempfile.TemporaryDirectory() as root:
        src, out = os.path.join(root, 'src'), os.path.join(root, 'out')
        os.makedirs(src)
        for name, content in [('conf.py', CONF), ('target.py', TARGET), ('index.rst', INDEX)]:
            with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
                f.write(content)
        if build_main(['-b', 'text', '-q', src, out]) != 0:
            raise RuntimeError('Sphinx text build failed')
        with open(os.path.join(out, 'index.txt'), encoding='utf-8') as f:
            text = f.read()
        headings = [line.partition('=')[0] for line in text.splitlines()]
        observe('property_heading', any(
            re.search(r'\bbaseclass_class_property\b', line)
            and re.search(r'\b(?:class[- ]?)?property\b', line, re.I)
            for line in headings
        ))
        return text

case('text', lambda: render())
