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
from functools import singledispatch


@singledispatch
def func(arg, kwarg=None):
    """func(int) -> int
    func(str) -> str
    Body of func.
    """


@func.register(int)
def _func_int(arg, kwarg=None):
    pass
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
            doccls = app.registry.documenters['function']
            options = process_documenter_options(doccls, app.config, {})
            state = Mock()
            state.document.settings.tab_width = 8
            bridge = DocumenterBridge(app.env, LoggingReporter(''), options, 1, state)
            doccls(bridge, 'target.func').generate()
            lines = list(bridge.result)
        finally:
            sys.path.remove(src)
    prefix = '.. py:function:: '
    start = next(i for i, line in enumerate(lines) if line.startswith(prefix))
    end = lines.index('', start)
    sigs = [lines[start][len(prefix):].rstrip()]
    indent = ' ' * len(prefix)
    sigs.extend(line[len(indent):].rstrip() if line.startswith(indent) else line
                for line in lines[start + 1:end] if not line.lstrip().startswith(':'))
    observe('has_int', 'func(int) -> int' in sigs)
    observe('has_str', 'func(str) -> str' in sigs)
    observe('body', [line.strip() for line in lines[end + 1:] if line.strip()])


case('singledispatch_overloads', lambda: run())
