from desa_obs import case, observe
import os
import sys
import tempfile

sys.dont_write_bytecode = True


def build(pkg, module, extra_conf, rst):
    from sphinx.application import Sphinx
    conf = "project = 'p'\nextensions = ['sphinx.ext.autodoc']\nautodoc_typehints = 'description'\n" + extra_conf
    with tempfile.TemporaryDirectory(prefix='sphinx-adv-') as root:
        srcdir, outdir, doctreedir, pkgdir = [os.path.join(root, n) for n in ('docs', 'out', 'doctrees', pkg)]
        os.makedirs(srcdir)
        os.makedirs(pkgdir)
        for path, data in ((pkg + '/__init__.py', module), ('docs/conf.py', conf), ('docs/index.rst', rst)):
            with open(os.path.join(root, path), 'w', encoding='utf8') as f:
                f.write(data)
        sys.path.append(root)
        try:
            app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'text', status=None, warning=None, freshenv=True)
            app.build()
            with open(os.path.join(outdir, 'index.txt'), encoding='utf8') as f:
                return ' '.join(f.read().split())
        finally:
            sys.path.remove(root)


def box():
    module = '''class Box:
    """A box.

    :param x: the x value
    :type y: int
    """

    def __init__(self, x: int, y: int) -> None:
        pass
'''
    observe('box_text', build('advbox', module, '', '.. autoclass:: advbox.Box\n'))


def new():
    module = '''class WithNew:
    """Class using __new__.

    :param i: an int
    """

    def __new__(cls, i: int) -> 'WithNew':
        return super().__new__(cls)
'''
    observe('new_text', build('advnew', module, "autodoc_typehints_description_target = 'documented_params'\n", '.. autoclass:: advnew.WithNew\n'))


case('box_default_target', box)
case('new_documented_params', new)
