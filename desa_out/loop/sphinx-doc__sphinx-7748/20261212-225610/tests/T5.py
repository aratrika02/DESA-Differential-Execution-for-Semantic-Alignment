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
    @property
    def prop1(self):
        """DocstringSig.prop1(self)
        First line of docstring
        """
        return 123
'''


def run():
    with tempfile.TemporaryDirectory() as root:
        src = os.path.join(root, 'src')
        os.makedirs(src)
        for filename, text in [('conf.py', "extensions = ['sphinx.ext.autodoc']\n"), ('index.rst', 'test\n====\n'), ('target.py', TARGET)]:
            with open(os.path.join(src, filename), 'w', encoding='utf-8') as f:
                f.write(text)
        sys.path.insert(0, src)
        try:
            app = Sphinx(src, src, os.path.join(root, 'out'), os.path.join(root, 'doctrees'), 'html', status=None, warning=None, freshenv=True)
            app.build()
            app.env.temp_data.setdefault('docname', 'index')
            doccls = app.registry.documenters['class']
            options = process_documenter_options(doccls, app.config, {'members': None})
            state = Mock()
            state.document.settings.tab_width = 8
            bridge = DocumenterBridge(app.env, LoggingReporter(''), options, 1, state)
            doccls(bridge, 'target.DocstringSig').generate()
            lines = list(bridge.result)
        finally:
            sys.path.remove(src)
    start = next(i for i, line in enumerate(lines) if line.lstrip().startswith('.. py:method:: DocstringSig.prop1'))
    end = lines.index('', start)
    observe('header', [line.strip() for line in lines[start:end] if not line.lstrip().startswith(':')])
    observe('property_option', any(line.strip() == ':property:' for line in lines[start:end]))
    observe('body', [line.strip() for line in lines[end + 1:] if line.strip()])


case('property_signature_stripping', lambda: run())
