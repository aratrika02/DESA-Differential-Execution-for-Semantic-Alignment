from desa_obs import case, observe
import os
import sys
import tempfile

sys.dont_write_bytecode = True


def run():
    from sphinx.application import Sphinx

    module = '''class DocumentedInit:
    """Class docstring."""

    def __init__(self, x: int) -> None:
        """Init docstring.

        :param x: Some integer
        """
'''
    conf = "project = 'sphinx-issue-9575'\nextensions = ['sphinx.ext.autodoc']\nautodoc_typehints = 'description'\nautodoc_typehints_description_target = 'documented'\n"
    rst = '.. autoclass:: sample_package.DocumentedInit\n   :special-members: __init__\n'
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
                class_text, _, init_text = f.read().partition('__init__(')
            observe('class_text', ' '.join(class_text.split()))
            observe('init_text', ' '.join(init_text.split()))
        finally:
            sys.path.remove(root)


case('documented_target_initializer', lambda: run())
