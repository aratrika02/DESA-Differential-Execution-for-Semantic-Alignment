from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from sphinx.application import Sphinx


def render():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        decorator = '''from functools import wraps

def decorate(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
'''
        (src / 'nap_deco.py').write_text(decorator, encoding='utf-8')
        (src / 'nap_target.py').write_text(decorator + '''
from nap_deco import decorate as foreign_decorator

class SameModule:
    @decorate
    def __init__(self):
        """SameModule.__init__ DOCSTRING."""

class Outer:
    class Nested:
        @foreign_decorator
        def __init__(self):
            """Outer.Nested.__init__ DOCSTRING."""
''', encoding='utf-8')
        (src / 'conf.py').write_text("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\nnapoleon_include_init_with_doc = True\nmaster_doc = 'index'\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n\n.. autoclass:: nap_target.SameModule\n   :members:\n\n.. autoclass:: nap_target.Outer.Nested\n   :members:\n', encoding='utf-8')
        sys.path.append(str(src))
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'text', status=None, warning=None, freshenv=True)
        app.build()
        return (root / 'out' / 'index.txt').read_text(encoding='utf-8')


case('text', lambda: render())
