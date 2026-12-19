"""Reproduce: decorated __init__ is not documented by napoleon.

napoleon's _skip_member() looks up the owning class via
``obj.__globals__[cls_path]``.  For a method wrapped with functools.wraps by a
decorator defined in *another* module, ``obj.__globals__`` is the decorator
module's globals, which does not contain the class, so cls_is_owner becomes
False and the documented __init__ is skipped (not documented), even though
``napoleon_include_init_with_doc = True``.
"""
import os
import sys
import tempfile

tmpdir = tempfile.mkdtemp(prefix='napoleon_repro_')
srcdir = os.path.join(tmpdir, 'src')
outdir = os.path.join(tmpdir, 'out')
doctreedir = os.path.join(tmpdir, 'doctrees')
os.makedirs(srcdir)

FILES = {
    # decorator lives in its own module, like tensorpack's decorators
    'deco.py': '''\
import functools


def mydecorator(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''',
    'target.py': '''\
from deco import mydecorator


class Foo:
    @mydecorator
    def __init__(self):
        """Foo.__init__ DOCSTRING."""


class Bar:
    def __init__(self):
        """Bar.__init__ DOCSTRING."""
''',
    'conf.py': '''\
import os
import sys
sys.path.insert(0, os.path.abspath('.'))

extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']
napoleon_include_init_with_doc = True
master_doc = 'index'
''',
    'index.rst': '''\
Test
====

.. autoclass:: target.Foo
   :members:

.. autoclass:: target.Bar
   :members:
''',
}

for name, content in FILES.items():
    with open(os.path.join(srcdir, name), 'w') as f:
        f.write(content)

sys.path.insert(0, srcdir)

from sphinx.application import Sphinx  # noqa: E402
from sphinx.ext.napoleon import _skip_member  # noqa: E402

app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'text',
             status=None, warning=None, freshenv=True)
app.build()

with open(os.path.join(outdir, 'index.txt')) as f:
    output = f.read()

print('--- generated text output ---')
print(output)
print('--- end of output ---')

import target  # noqa: E402

for cls in (target.Foo, target.Bar):
    init = cls.__init__
    print('%s.__init__.__qualname__ = %r' % (cls.__name__, init.__qualname__))
    print('%s.__init__.__module__   = %r' % (cls.__name__, init.__module__))
    print('%s.__init__.__doc__      = %r' % (cls.__name__, init.__doc__))
    print("%r in %s.__init__.__globals__ = %r"
          % (cls.__name__, cls.__name__, cls.__name__ in init.__globals__))
    # autodoc passes skip=True for __init__ (special method, no :special-members:)
    res = _skip_member(app, 'class', '__init__', init, True, app.config)
    print('_skip_member(app, "class", "__init__", %s.__init__, skip=True) -> %r'
          % (cls.__name__, res))

foo_documented = 'Foo.__init__ DOCSTRING' in output
bar_documented = 'Bar.__init__ DOCSTRING' in output
print('decorated __init__ (Foo) docstring present in docs:', foo_documented)
print('plain __init__ (Bar) docstring present in docs:', bar_documented)

if bar_documented and not foo_documented:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
