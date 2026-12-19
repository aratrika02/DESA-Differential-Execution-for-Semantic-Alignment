from desa_obs import case, observe
import os
import sys
import tempfile
import textwrap

sys.dont_write_bytecode = True
from sphinx.application import Sphinx


def run():
    with tempfile.TemporaryDirectory(prefix='sphinx-9575-') as root:
        src = os.path.join(root, 'docs')
        out = os.path.join(root, 'out')
        os.mkdir(src)
        os.mkdir(os.path.join(root, 'sample_package'))
        files = (
            ('sample_package/__init__.py', '''
                class Square:
                    """A class representing a square figure."""

                    def __init__(self, width: int, height: int) -> None:
                        self.width = width
                        self.height = height
            '''),
            ('docs/conf.py', '''
                project = 'sphinx-issue-9575'
                extensions = ['sphinx.ext.autodoc']
                autodoc_typehints = 'description'
            '''),
            ('docs/index.rst', '''
                .. autoclass:: sample_package.Square
                   :members:
            '''),
        )
        for name, content in files:
            with open(os.path.join(root, name), 'w', encoding='utf8') as f:
                f.write(textwrap.dedent(content).lstrip('\n'))
        sys.path.insert(0, root)
        app = Sphinx(src, src, out, os.path.join(root, 'doctrees'), 'text',
                     status=None, warning=None, freshenv=True)
        app.build()
        with open(os.path.join(out, 'index.txt'), encoding='utf8') as f:
            observe('square', ' '.join(f.read().replace('*', '').split()))


case('build_square', lambda: run())
