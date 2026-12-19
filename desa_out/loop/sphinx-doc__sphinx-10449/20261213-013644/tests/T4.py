from desa_obs import case, observe
import os
import sys
import tempfile

sys.dont_write_bytecode = True


def run():
    from sphinx.application import Sphinx

    module = '''class WithNew:
    """Class using __new__."""

    def __new__(cls, i: int) -> 'WithNew':
        return super().__new__(cls)
'''
    conf = "project = 'sphinx-issue-9575'\nextensions = ['sphinx.ext.autodoc']\nautodoc_typehints = 'description'\nautodoc_typehints_description_target = 'documented_params'\n"
    rst = '.. autoclass:: sample_package.WithNew\n'
    with tempfile.TemporaryDirectory(prefix='sphinx-9575-') as root:
        srcdir, outdir, doctreedir, pkgdir = [os.path.join(root, name) for name in ('docs', 'out', 'doctrees', 'sample_package')]
        os.makedirs(srcdir)
        os.makedirs(pkgdir)
        for path, data in (('sample_package/__init__.py', module), ('docs/conf.py', conf), ('docs/index.rst', rst)):
            with open(os.path.join(root, path), 'w', encoding='utf8') as f:
                f.write(data)
        sys.path.append(root)
        try:
            app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'text', status=None, warning=None, freshenv=True)
            app.build()
            with open(os.path.join(outdir, 'index.txt'), encoding='utf8') as f:
                observe('class_text', ' '.join(f.read().split()))
        finally:
            sys.path.remove(root)


case('new_documented_params_target', lambda: run())
