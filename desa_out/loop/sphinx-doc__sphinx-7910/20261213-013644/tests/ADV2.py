from desa_obs import case, observe
import sys, os, tempfile
from sphinx.application import Sphinx
from sphinx.ext.autodoc import Options

tmp = tempfile.mkdtemp(prefix='nap_adv2_')
out = tempfile.mkdtemp(prefix='nap_adv2_out_')
with open(os.path.join(tmp, 'adv2deco.py'), 'w') as f:
    f.write('''from functools import wraps

def deco(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper
''')
with open(os.path.join(tmp, 'adv2target.py'), 'w') as f:
    f.write('''from adv2deco import deco

class Dec:
    @deco
    def __init__(self):
        """Dec init doc."""

class Undoc:
    @deco
    def __init__(self):
        pass

class Plain:
    def __init__(self):
        """Plain init doc."""
''')
with open(os.path.join(tmp, 'conf.py'), 'w') as f:
    f.write("extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon']\nnapoleon_include_init_with_doc = True\nmaster_doc = 'index'\n")
with open(os.path.join(tmp, 'index.rst'), 'w') as f:
    f.write('Test\n====\n')
sys.path.append(tmp)

import adv2target

app = Sphinx(tmp, tmp, os.path.join(out, 'o'), os.path.join(out, 'd'), 'text', status=None, warning=None, freshenv=True)


def emit(obj):
    return list(app.events.emit('autodoc-skip-member', 'class', '__init__', obj, True, Options()))


case('decorated_results', lambda: emit(adv2target.Dec.__init__))
case('undocumented_results', lambda: emit(adv2target.Undoc.__init__))
case('plain_results', lambda: emit(adv2target.Plain.__init__))
