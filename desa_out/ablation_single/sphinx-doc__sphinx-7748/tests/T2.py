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
        Overload.meth()
        meth(value, count=1) -> bool
        Method documentation.
        """
'''


def document(app):
    app.env.temp_data.setdefault('docname', 'index')
    doccls = app.registry.documenters['method']
    options = process_documenter_options(doccls, app.config, {})
    state = Mock()
    state.document.settings.tab_width = 8
    bridge = DocumenterBridge(app.env, LoggingReporter(''), options, 1, state)
    doccls(bridge, 'target.Overload.meth').generate()
    lines = list(bridge.result)
    prefix = '.. py:method:: '
    start = next(i for i, line in enumerate(lines) if line.startswith(prefix))
    signatures = [lines[start][len(prefix):]]
    for line in lines[start + 1:]:
        if not line.startswith(' ' * len(prefix) + 'Overload.meth('):
            break
        signatures.append(line[len(prefix):])
    observe('signatures', sorted(signatures))
    return [line.strip() for line in lines[start + len(signatures):]
            if line.strip() and not line.lstrip().startswith(':')]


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
        case('body', lambda: document(app))
    finally:
        sys.path.remove(srcdir)
