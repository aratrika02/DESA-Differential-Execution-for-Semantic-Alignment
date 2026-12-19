from desa_obs import case, observe
import os
import tempfile
from sphinx.cmd.build import build_main

TARGET = '''
class Holder:
    """Holder class."""

    @property
    def _plain_private(self):
        """Plain private getter docs."""
        return 1

    @classmethod
    @property
    def _secret_class_property(cls) -> int:
        """Secret class getter docs."""
        return 5

    @classmethod
    @property
    def excluded_cp(cls):
        """Excluded getter docs."""
        return 'x'
'''
INDEX = '.. autoclass:: target.Holder\n   :members:\n   :private-members:\n   :exclude-members: excluded_cp\n'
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
            return f.read()

case('text', lambda: render())
