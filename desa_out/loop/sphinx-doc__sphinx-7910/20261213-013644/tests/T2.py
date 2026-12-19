from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from sphinx.application import Sphinx
from sphinx.ext.autodoc import Options


def decision():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'nap_deco.py').write_text('''from functools import wraps

def decorate(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''', encoding='utf-8')
        (root / 'nap_target.py').write_text('''from nap_deco import decorate

class Foo:
    @decorate
    def __init__(self):
        """Foo.__init__ DOCSTRING."""
''', encoding='utf-8')
        (root / 'conf.py').write_text("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\nnapoleon_include_init_with_doc = True\nmaster_doc = 'index'\n", encoding='utf-8')
        (root / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        sys.path.append(tmp)
        from nap_target import Foo
        app = Sphinx(tmp, tmp, str(root / 'out'), str(root / 'doctrees'), 'text', status=None, warning=None, freshenv=True)
        return app.emit_firstresult('autodoc-skip-member', 'class', '__init__', Foo.__init__, True, Options())


case('decision', lambda: decision())
