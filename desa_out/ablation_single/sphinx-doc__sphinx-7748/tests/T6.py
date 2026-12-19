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
class Overload:
    def meth(self):
        """meth(int) -> int
        meth(str) -> str
        Method documentation.
        """
'''


def document(app, name, label):
    app.env.temp_data.setdefault('docname', 'index')
    doccls = app.registry.documenters['method']
    options = process_documenter_options(doccls, app.config, {})
    state = Mock()
    state.document.settings.tab_width = 8
    bridge = DocumenterBridge(app.env, LoggingReporter(''), options, 1, state)
    doccls(bridge, name).generate()
    lines = [line.strip() for line in bridge.result]
    start = next(i for i, line in enumerate(lines) if line.startswith('.. py:method:: '))
    end = next(i for i in range(start + 1, len(lines))
               if not lines[i] or lines[i].startswith(':'))
    observe(label + '_header', lines[start:end])
    return lines[end:]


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
        app.config.autodoc_docstring_signature = False
        case('disabled_body', lambda: document(app, 'target.Overload.meth', 'disabled'))
        app.config.autodoc_docstring_signature = True
        case('explicit_body', lambda: document(app, 'target.Overload.meth(chosen)', 'explicit'))
    finally:
        sys.path.remove(srcdir)
