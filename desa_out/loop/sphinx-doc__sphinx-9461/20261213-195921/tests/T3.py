from desa_obs import case, observe
import os
import tempfile
from sphinx.cmd.build import build_main

TARGET = '''
from abc import ABCMeta, abstractmethod

class MetaClass(ABCMeta):
    """Example metaclass."""

    @classmethod
    @property
    def metaclass_class_property(cls):
        """Metaclass property getter documentation."""
        return 'meta value'

    @classmethod
    @property
    @abstractmethod
    def metaclass_abstract_class_property(cls):
        """Abstract metaclass getter documentation."""
        return 'abstract meta value'
'''
INDEX = '.. autoclass:: target.MetaClass\n   :members:\n'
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
