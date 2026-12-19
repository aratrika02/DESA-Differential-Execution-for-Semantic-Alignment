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
        (src / 'adv4_deco.py').write_text('''from functools import wraps

def decorate(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''', encoding='utf-8')
        (src / 'adv4_target.py').write_text('''from adv4_deco import decorate

class Err(Exception):
    @decorate
    def __init__(self):
        """Err init marker."""

    def _hidden(self):
        """Public meta marker.

        :meta public:
        """

    def shown(self):
        """Private meta marker.

        :meta private:
        """

    def skipme(self):
        """Excluded marker."""
''', encoding='utf-8')
        (src / 'conf.py').write_text("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\nnapoleon_include_init_with_doc = True\nmaster_doc = 'index'\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n\n.. autoexception:: adv4_target.Err\n   :members:\n   :exclude-members: skipme\n', encoding='utf-8')
        sys.path.append(str(src))
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'text', status=None, warning=None, freshenv=True)
        app.build()
        return (root / 'out' / 'index.txt').read_text(encoding='utf-8')


case('text', lambda: render())
