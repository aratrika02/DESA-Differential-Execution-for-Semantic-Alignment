"""Reproduce: linkcheck does not check local (internal) links.

Scenario from the issue: a document with one broken external link and one
broken local link.  ``make linkcheck`` reports the external one as broken but
only prints ``-local-`` for the local one, so the broken local link is never
reported and the build does not fail.
"""
import io
import os
import tempfile
from os import path

from sphinx.application import Sphinx

INDEX_RST = """\
broken external-link_
broken local-link_

.. _external-link: https://lkfqhlkghflkhs
.. _local-link: doesntexist
"""

CONF_PY = """\
master_doc = 'index'
source_suffix = '.rst'
exclude_patterns = ['_build']
# The external link is not the subject of this reproduction and there is no
# network here, so keep it out of the way.
linkcheck_ignore = [r'https://lkfqhlkghflkhs']
"""


def main():
    tmpdir = tempfile.mkdtemp(prefix='sphinx-linkcheck-local-')
    srcdir = path.join(tmpdir, 'src')
    outdir = path.join(tmpdir, 'out')
    doctreedir = path.join(tmpdir, 'doctrees')
    os.makedirs(srcdir)

    with open(path.join(srcdir, 'conf.py'), 'w') as f:
        f.write(CONF_PY)
    with open(path.join(srcdir, 'index.rst'), 'w') as f:
        f.write(INDEX_RST)

    status = io.StringIO()
    warning = io.StringIO()
    app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'linkcheck',
                 status=status, warning=warning, freshenv=True)
    app.build()

    with open(path.join(outdir, 'output.txt')) as f:
        output = f.read()

    print('--- linkcheck output.txt ---')
    print(output, end='')
    print('--- end of output.txt ---')
    print('build statuscode: %r' % (app.statuscode,))
    print('--- status stream ---')
    print(status.getvalue(), end='')
    print('--- warning stream ---')
    print(warning.getvalue(), end='')
    print('--- end of streams ---')

    lines = output.splitlines()
    local_broken = [ln for ln in lines if 'doesntexist' in ln and '[broken]' in ln]
    local_only = [ln for ln in lines if 'doesntexist' in ln and '[local]' in ln]

    if local_broken:
        print('The broken local link was checked and reported as broken: %r'
              % (local_broken,))
        print('BUG_NOT_REPRODUCED')
    else:
        print('The broken local link was NOT checked; it is only reported as '
              '"local" (output.txt line(s): %r) and the build statuscode is %r.'
              % (local_only, app.statuscode))
        print('BUG_REPRODUCED')


main()
