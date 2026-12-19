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
                def identity(x: int) -> int:
                    return x

                def silent() -> None:
                    pass

                def described() -> None:
                    """Do nothing.

                    :return: Nothing.
                    """
            '''),
            ('docs/conf.py', '''
                project = 'sphinx-issue-9575'
                extensions = ['sphinx.ext.autodoc']
                autodoc_typehints = 'description'
                autodoc_typehints_description_target = 'documented_params'
            '''),
            ('docs/index.rst', '.. autofunction:: sample_package.identity\n'),
            ('docs/silent.rst', ':orphan:\n\n.. autofunction:: sample_package.silent\n'),
            ('docs/described.rst', ':orphan:\n\n.. autofunction:: sample_package.described\n'),
        )
        for name, content in files:
            with open(os.path.join(root, name), 'w', encoding='utf8') as f:
                f.write(textwrap.dedent(content).lstrip('\n'))
        sys.path.insert(0, root)
        app = Sphinx(src, src, out, os.path.join(root, 'doctrees'), 'text',
                     status=None, warning=None, freshenv=True)
        app.build()
        for name, page in (('identity', 'index'), ('silent', 'silent'), ('described', 'described')):
            with open(os.path.join(out, page + '.txt'), encoding='utf8') as f:
                observe(name, ' '.join(f.read().replace('*', '').split()))


case('build_documented_params_functions', lambda: run())
