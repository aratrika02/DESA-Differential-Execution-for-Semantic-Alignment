from desa_obs import case, observe
import os
import tempfile
from sphinx.cmd.build import build_main

TARGET = '''
from abc import ABC, abstractmethod

class BaseClass(ABC):
    @classmethod
    @property
    @abstractmethod
    def baseclass_abstract_class_property(cls):
        """Base abstract getter documentation."""
        return 'base value'

class SubClass(BaseClass):
    @classmethod
    @property
    @abstractmethod
    def subclass_abstract_class_property(cls):
        """Subclass abstract getter documentation."""
        return 'subclass value'
'''
INDEX = '.. autoclass:: target.BaseClass\n   :members:\n\n.. autoclass:: target.SubClass\n   :members:\n'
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
