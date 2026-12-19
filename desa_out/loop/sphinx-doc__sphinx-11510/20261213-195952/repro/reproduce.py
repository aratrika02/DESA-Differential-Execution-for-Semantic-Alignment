"""Reproduce: source-read event does not modify include'd files source."""
import os
import re
import shutil
import tempfile

from sphinx.application import Sphinx

CONF_PY = """\
import sys
import os

sys.path.insert(0, os.path.abspath('.'))

extensions = [
        'my-extension'
]
"""

INDEX_RST = """\
This is a test
==============

.. include:: something-to-include.rst

&REPLACE_ME;
"""

INCLUDED_RST = """\
Testing
=======

&REPLACE_ME;
"""

EXTENSION_PY = """\
#!/usr/bin/env python3

from sphinx.application import Sphinx


__version__ = '1.0'


def subst_vars_replace(app: Sphinx, docname, source):
    result = source[0]
    result = result.replace("&REPLACE_ME;", "REPLACED")
    source[0] = result


def setup(app: Sphinx):

    app.connect('source-read', subst_vars_replace)

    return dict(
        version=__version__,
        parallel_read_safe=True,
        parallel_write_safe=True
    )
"""


def extract_section(html, section_id):
    """Return the markup of the element whose id is ``section_id``."""
    match = re.search(
        r'<(section|div)[^>]*id="%s"[^>]*>' % re.escape(section_id), html
    )
    if not match:
        return None
    tag = match.group(1)
    end = html.find('</%s>' % tag, match.end())
    if end == -1:
        return html[match.start():]
    return html[match.start():end + len('</%s>' % tag)]


def main():
    tmpdir = tempfile.mkdtemp(prefix='sphinx-include-repro-')
    try:
        srcdir = os.path.join(tmpdir, 'src')
        outdir = os.path.join(tmpdir, 'build')
        doctreedir = os.path.join(tmpdir, 'doctrees')
        os.makedirs(srcdir)

        with open(os.path.join(srcdir, 'conf.py'), 'w') as f:
            f.write(CONF_PY)
        with open(os.path.join(srcdir, 'index.rst'), 'w') as f:
            f.write(INDEX_RST)
        with open(os.path.join(srcdir, 'something-to-include.rst'), 'w') as f:
            f.write(INCLUDED_RST)
        with open(os.path.join(srcdir, 'my-extension.py'), 'w') as f:
            f.write(EXTENSION_PY)

        app = Sphinx(
            srcdir=srcdir,
            confdir=srcdir,
            outdir=outdir,
            doctreedir=doctreedir,
            buildername='html',
            status=None,
            warning=None,
            freshenv=True,
        )
        app.build()

        with open(os.path.join(outdir, 'index.html')) as f:
            html = f.read()

        section = extract_section(html, 'testing')
        print('--- generated HTML for the included section ---')
        print(section if section is not None else '<section not found>')
        print('--- end of section ---')

        leftover = html.count('REPLACE_ME')
        print('occurrences of "REPLACE_ME" in build/index.html: %d' % leftover)

        if leftover:
            print('BUG: the source-read event did not modify the source of the '
                  'included file; "&amp;REPLACE_ME;" is still present in '
                  'build/index.html')
            print('BUG_REPRODUCED')
        else:
            print('The source-read event modified the included file source; '
                  'no "REPLACE_ME" left in build/index.html')
            print('BUG_NOT_REPRODUCED')
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


main()
