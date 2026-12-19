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
def func(*args):
    """func(value) -> int
    Function documentation.
    """
'''


def document(app):
    seen = []

    def rewrite(app, what, name, obj, options, signature, return_annotation):
        annotation = return_annotation
        if isinstance(annotation, str):
            annotation = annotation.strip()
            if annotation.startswith('->'):
                annotation = annotation[2:].strip()
        seen.append([what, name, signature, annotation])
        return '(replacement=0)', 'bytes'

    app.connect('autodoc-process-signature', rewrite)
    app.env.temp_data.setdefault('docname', 'index')
    doccls = app.registry.documenters['function']
    options = process_documenter_options(doccls, app.config, {})
    state = Mock()
    state.document.settings.tab_width = 8
    bridge = DocumenterBridge(app.env, LoggingReporter(''), options, 1, state)
    doccls(bridge, 'target.func').generate()
    observe('event_arguments', seen)
    return list(bridge.result)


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
        case('lines', lambda: document(app))
    finally:
        sys.path.remove(srcdir)
