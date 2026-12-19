"""Reproduce: members decorated with both @classmethod and @property are not
documented by sphinx.ext.autodoc (Sphinx 4.2.0, Python 3.9).

The script builds a tiny Sphinx project in a temporary directory (nothing is
written into the repository) and inspects the generated text output.
"""
import os
import sys
import tempfile

import sphinx
from sphinx.cmd.build import build_main

TARGET = '''
class BaseClass:
    """Base class."""

    @property
    def baseclass_property(self):
        """Some instance property."""
        return "property"

    @classmethod
    @property
    def baseclass_class_property(cls):
        """Some class property."""
        return "class property"


class SubClass(BaseClass):
    """Sub class."""

    @classmethod
    @property
    def subclass_class_property(cls):
        """Some subclass class property."""
        return "subclass class property"
'''

CONF = '''
import os
import sys
sys.path.insert(0, os.path.abspath('.'))
extensions = ['sphinx.ext.autodoc']
master_doc = 'index'
project = 'demo'
'''

INDEX = '''
.. autoclass:: target.BaseClass
   :members:

.. autoclass:: target.SubClass
   :members:
'''

tmpdir = tempfile.mkdtemp(prefix='sphinx_classprop_')
srcdir = os.path.join(tmpdir, 'src')
outdir = os.path.join(tmpdir, 'out')
os.makedirs(srcdir)

with open(os.path.join(srcdir, 'conf.py'), 'w') as f:
    f.write(CONF)
with open(os.path.join(srcdir, 'index.rst'), 'w') as f:
    f.write(INDEX)
with open(os.path.join(srcdir, 'target.py'), 'w') as f:
    f.write(TARGET)

sys.path.insert(0, srcdir)

status = build_main(['-b', 'text', '-q', srcdir, outdir])
print('sphinx version:', sphinx.__version__)
print('python version:', sys.version.split()[0])
print('build exit status:', status)

with open(os.path.join(outdir, 'index.txt')) as f:
    output = f.read()

print('---- generated text output ----')
print(output)
print('---- end of output ----')

# The regular @property is documented; the @classmethod @property ones are not.
expected_docstrings = [
    'Some instance property.',
    'Some class property.',
    'Some subclass class property.',
]
expected_names = [
    'baseclass_property',
    'baseclass_class_property',
    'subclass_class_property',
]

missing_docstrings = [d for d in expected_docstrings if d not in output]
missing_names = [n for n in expected_names if n not in output]
print('missing docstrings:', missing_docstrings)
print('missing member names:', missing_names)

if 'Some class property.' in missing_docstrings or 'Some subclass class property.' in missing_docstrings:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
