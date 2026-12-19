"""Reproduce sphinx issue #9575: autodoc_typehints = "description" adds a
return type ("rtype") to a class documented with autoclass."""

import os
import sys
import tempfile
import textwrap

from sphinx.application import Sphinx

tmpdir = tempfile.mkdtemp(prefix='sphinx-9575-')
srcdir = os.path.join(tmpdir, 'docs')
outdir = os.path.join(tmpdir, 'out')
doctreedir = os.path.join(tmpdir, 'doctrees')
pkgdir = os.path.join(tmpdir, 'sample_package')

os.makedirs(srcdir)
os.makedirs(pkgdir)

with open(os.path.join(pkgdir, '__init__.py'), 'w') as f:
    f.write(textwrap.dedent('''\
        class Square:
            """A class representing a square figure."""

            def __init__(self, width: int, height: int) -> None:
                self.width = width
                self.height = height
        '''))

with open(os.path.join(srcdir, 'conf.py'), 'w') as f:
    f.write(textwrap.dedent('''\
        import os
        import sys
        sys.path.insert(0, os.path.abspath('..'))

        project = 'sphinx-issue-9575'
        extensions = ['sphinx.ext.autodoc']
        autodoc_typehints = "description"
        '''))

with open(os.path.join(srcdir, 'index.rst'), 'w') as f:
    f.write(textwrap.dedent('''\
        Welcome
        =======

        .. autoclass:: sample_package.Square
           :members:
        '''))

sys.path.insert(0, tmpdir)

app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'text',
             status=None, warning=None, freshenv=True)
app.build()

with open(os.path.join(outdir, 'index.txt'), encoding='utf8') as f:
    output = f.read()

print('----- generated text output -----')
print(output)
print('----- end of output -----')

# The class itself has no return value; a "Return type" field in the class
# description is the reported bug.
class_section = output.split('class sample_package.Square', 1)[-1]
if 'Return type:' in class_section:
    print('BUG: the class description contains a "Return type" field:')
    for line in class_section.splitlines():
        if 'Return type' in line or line.strip() == 'None':
            print('  ' + line)
    print('BUG_REPRODUCED')
else:
    print('No "Return type" field found for the class.')
    print('BUG_NOT_REPRODUCED')
