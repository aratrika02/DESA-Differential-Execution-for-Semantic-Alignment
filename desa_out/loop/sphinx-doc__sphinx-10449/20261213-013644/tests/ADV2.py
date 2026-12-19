from desa_obs import case, observe
import os
import sys
import tempfile

sys.dont_write_bytecode = True


def run():
    from sphinx.application import Sphinx
    module = '''class Pair:
    """A pair.

    :param int x: first
    """

    def __init__(self, x, y: str) -> None:
        pass
'''
    conf = "project = 'p'\nextensions = ['sphinx.ext.autodoc']\nautodoc_typehints = 'description'\n"
    rst = '.. autoclass:: advpair.Pair\n'
    with tempfile.TemporaryDirectory(prefix='sphinx-adv2-') as root:
        srcdir, outdir, doctreedir, pkgdir = [os.path.join(root, n) for n in ('docs', 'out', 'doctrees', 'advpair')]
        os.makedirs(srcdir)
        os.makedirs(pkgdir)
        for path, data in (('advpair/__init__.py', module), ('docs/conf.py', conf), ('docs/index.rst', rst)):
            with open(os.path.join(root, path), 'w', encoding='utf8') as f:
                f.write(data)
        sys.path.append(root)
        try:
            app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'text', status=None, warning=None, freshenv=True)
            app.build()
            with open(os.path.join(outdir, 'index.txt'), encoding='utf8') as f:
                observe('cls_text', ' '.join(f.read().split()))
        finally:
            sys.path.remove(root)


case('inline_typed_param_class', run)
