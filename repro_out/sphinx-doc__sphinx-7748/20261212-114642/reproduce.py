"""Reproduce: autodoc_docstring_signature only picks up the first signature
of an overloaded method (SWIG-style docstrings list all overloads at the top).
"""
import os
import shutil
import sys
import tempfile
from unittest.mock import Mock

from sphinx.application import Sphinx
from sphinx.ext.autodoc.directive import DocumenterBridge, process_documenter_options
from sphinx.util.docutils import LoggingReporter

TARGET = '''
class Overload(object):
    def meth(self):
        """meth(int) -> int
        meth(str) -> str
        First line of docstring
        """
'''


def do_autodoc(app, objtype, name, options=None):
    if options is None:
        options = {}
    app.env.temp_data.setdefault('docname', 'index')  # set dummy docname
    doccls = app.registry.documenters[objtype]
    docoptions = process_documenter_options(doccls, app.config, options)
    state = Mock()
    state.document.settings.tab_width = 8
    bridge = DocumenterBridge(app.env, LoggingReporter(''), docoptions, 1, state)
    documenter = doccls(bridge, name)
    documenter.generate()
    return bridge.result


def main():
    tmpdir = tempfile.mkdtemp()
    srcdir = os.path.join(tmpdir, 'src')
    outdir = os.path.join(tmpdir, 'out')
    doctreedir = os.path.join(tmpdir, 'doctrees')
    os.makedirs(srcdir)
    try:
        with open(os.path.join(srcdir, 'conf.py'), 'w') as f:
            f.write("extensions = ['sphinx.ext.autodoc']\n")
        with open(os.path.join(srcdir, 'index.rst'), 'w') as f:
            f.write("test\n====\n")
        with open(os.path.join(srcdir, 'target.py'), 'w') as f:
            f.write(TARGET)

        sys.path.insert(0, srcdir)
        app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'html',
                     status=None, warning=None, freshenv=True)
        app.build()

        actual = list(do_autodoc(app, 'class', 'target.Overload', {'members': None}))
        print("--- generated autodoc output ---")
        for line in actual:
            print(repr(line))
        print("--- end ---")

        sig_lines = [l for l in actual if 'py:method::' in l]
        body_lines = [l for l in actual if 'meth(str) -> str' in l and 'py:method::' not in l]
        print("signature lines: %r" % (sig_lines,))
        print("docstring body lines still holding an overload: %r" % (body_lines,))

        if len(sig_lines) == 2 and not body_lines:
            print("BUG_NOT_REPRODUCED")
        else:
            print("Only the first overloaded signature was picked up; the second "
                  "one stayed in the docstring body instead of becoming a signature.")
            print("BUG_REPRODUCED")
    finally:
        sys.path.remove(srcdir)
        shutil.rmtree(tmpdir, ignore_errors=True)


main()
