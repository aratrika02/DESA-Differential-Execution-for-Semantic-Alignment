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
                def plain_function(a: int) -> int:
                    """A function."""
                    return a

                class WithMethod:
                    """Class with a method."""

                    def method(self, a: int) -> int:
                        """A method."""
                        return a
            '''),
            ('docs/conf.py', '''
                project = 'sphinx-issue-9575'
                extensions = ['sphinx.ext.autodoc']
                autodoc_typehints = 'description'
            '''),
            ('docs/index.rst', '''
                .. autofunction:: sample_package.plain_function

                .. autoclass:: sample_package.WithMethod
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
            function, _, rest = f.read().partition('class sample_package.WithMethod')
        cls, _, method = rest.partition('method(')
        for name, section in (('function_text', function), ('class_text', cls), ('method_text', method)):
            observe(name, ' '.join(section.replace('*', '').split()))


case('build_function_and_method', lambda: run())
