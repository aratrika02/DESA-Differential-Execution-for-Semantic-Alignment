from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from sphinx.application import Sphinx
from sphinx.ext.autodoc import Options


def decisions():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'nap_deco.py').write_text('''from functools import wraps

def keep_metadata(func):
    return wraps(func)(lose_metadata(func))

def lose_metadata(func):
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''', encoding='utf-8')
        (root / 'nap_target.py').write_text('''from nap_deco import keep_metadata, lose_metadata

class Undocumented:
    @keep_metadata
    def __init__(self):
        pass

class NoWraps:
    @lose_metadata
    def __init__(self):
        """The decorator does not copy this docstring."""
''', encoding='utf-8')
        (root / 'conf.py').write_text("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\nnapoleon_include_init_with_doc = True\nmaster_doc = 'index'\n", encoding='utf-8')
        (root / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        sys.path.append(tmp)
        from nap_target import Undocumented, NoWraps
        app = Sphinx(tmp, tmp, str(root / 'out'), str(root / 'doctrees'), 'text', status=None, warning=None, freshenv=True)
        def skip(cls):
            return app.emit_firstresult('autodoc-skip-member', 'class', '__init__', cls.__init__, True, Options())
        return {'original_undocumented': skip(Undocumented), 'wrapper_has_no_doc': skip(NoWraps)}


case('decisions', lambda: decisions())
