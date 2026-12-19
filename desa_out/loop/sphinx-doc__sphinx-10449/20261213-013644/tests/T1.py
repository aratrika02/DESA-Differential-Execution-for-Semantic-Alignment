from desa_obs import case, observe
import os
import sys
import tempfile

sys.dont_write_bytecode = True


def run():
    from sphinx.application import Sphinx

    module = '''class Square:
    """A class representing a square figure."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
'''
    conf = "project = 'sphinx-issue-9575'\nextensions = ['sphinx.ext.autodoc']\nautodoc_typehints = 'description'\n"
    rst = 'Welcome\n=======\n\n.. autoclass:: sample_package.Square\n   :members:\n'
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
                observe('square_text', ' '.join(f.read().split()))
        finally:
            sys.path.remove(root)


case('square_default_target', lambda: run())
