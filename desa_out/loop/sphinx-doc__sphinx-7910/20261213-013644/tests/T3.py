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
        (src / 'nap_deco.py').write_text('''from functools import wraps

def decorate(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''', encoding='utf-8')
        (src / 'nap_target.py').write_text('''from nap_deco import decorate

class Implicit:
    @decorate
    def __init__(self):
        """Implicit constructor marker."""

class Explicit:
    @decorate
    def __init__(self):
        """Explicit constructor marker."""
''', encoding='utf-8')
        (src / 'conf.py').write_text("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\nnapoleon_include_init_with_doc = False\nmaster_doc = 'index'\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n\n.. autoclass:: nap_target.Implicit\n   :members:\n\n.. autoclass:: nap_target.Explicit\n   :members:\n   :special-members: __init__\n', encoding='utf-8')
        sys.path.append(str(src))
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'text', status=None, warning=None, freshenv=True)
        app.build()
        return (root / 'out' / 'index.txt').read_text(encoding='utf-8')


case('text', lambda: render())
