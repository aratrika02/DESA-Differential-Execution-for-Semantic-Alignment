from desa_obs import case, observe
import sys, os, tempfile
from unittest import mock

tmp = tempfile.mkdtemp(prefix='nap_adv_')
with open(os.path.join(tmp, 'advdeco.py'), 'w') as f:
    f.write('''from functools import wraps

def deco(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''')
with open(os.path.join(tmp, 'advtarget.py'), 'w') as f:
    f.write('''from advdeco import deco

class Err(Exception):
    @deco
    def __init__(self):
        """Err init doc."""

class Stacked:
    @deco
    @deco
    def __init__(self):
        """Stacked init doc."""

    @deco
    @deco
    def _priv(self):
        """Priv doc."""

class Undoc:
    @deco
    def __init__(self):
        pass

class Plain:
    def __init__(self):
        """Plain doc."""
''')
sys.path.insert(0, tmp)

from sphinx.ext.napoleon import Config, _skip_member
import advtarget


def skip(what, name, obj, **cfg):
    app = mock.Mock()
    app.config = Config(**cfg)
    return _skip_member(app, what, name, obj, True, mock.Mock())


case('exception_init', lambda: skip('exception', '__init__', advtarget.Err.__init__, napoleon_include_init_with_doc=True))
case('stacked_init', lambda: skip('class', '__init__', advtarget.Stacked.__init__, napoleon_include_init_with_doc=True))
case('private_stacked', lambda: skip('class', '_priv', advtarget.Stacked._priv, napoleon_include_private_with_doc=True))
case('flag_off', lambda: skip('class', '__init__', advtarget.Stacked.__init__, napoleon_include_init_with_doc=False))
case('undocumented', lambda: skip('class', '__init__', advtarget.Undoc.__init__, napoleon_include_init_with_doc=True))
case('plain_init', lambda: skip('class', '__init__', advtarget.Plain.__init__, napoleon_include_init_with_doc=True))
