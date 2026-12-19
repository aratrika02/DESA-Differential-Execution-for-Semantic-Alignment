from desa_obs import case, observe
import os
import sys
import tempfile
from unittest.mock import Mock

sys.dont_write_bytecode = True
from sphinx.application import Sphinx
from sphinx.ext.autodoc.directive import DocumenterBridge, process_documenter_options
from sphinx.util.docutils import LoggingReporter

TARGET = '''
class DocstringSig:
    def meth(self):
        """meth(FOO, BAR=1) -> BAZ
        First line of docstring
        """

    def meth2(self):
        """First line, no signature
        meth2(sample) -> int
        """
'''


def document(app, name):
    app.env.temp_data.setdefault('docname', 'index')
    doccls = app.registry.documenters['method']
    options = process_documenter_options(doccls, app.config, {})
    state = Mock()
    state.document.settings.tab_width = 8
    bridge = DocumenterBridge(app.env, LoggingReporter(''), options, 1, state)
    doccls(bridge, name).generate()
    return [line.strip() for line in bridge.result]


with tempfile.TemporaryDirectory() as tmpdir:
    srcdir = os.path.join(tmpdir, 'src')
    os.makedirs(srcdir)
    for name, text in [('conf.py', "extensions = ['sphinx.ext.autodoc']\n"),
                       ('index.rst', 'test\n====\n'), ('target.py', TARGET)]:
        with open(os.path.join(srcdir, name), 'w', encoding='utf-8') as f:
            f.write(text)
    sys.path.insert(0, srcdir)
    try:
        app = Sphinx(srcdir, srcdir, os.path.join(tmpdir, 'out'),
                     os.path.join(tmpdir, 'doctrees'), 'html',
                     status=None, warning=None, freshenv=True)
        app.build()
        case('single', lambda: document(app, 'target.DocstringSig.meth'))
        case('prose_first', lambda: document(app, 'target.DocstringSig.meth2'))
    finally:
        sys.path.remove(srcdir)
