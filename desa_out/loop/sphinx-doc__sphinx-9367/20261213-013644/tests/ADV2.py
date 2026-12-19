import os, sys, tempfile, importlib, types
from desa_obs import case, observe

tmp = tempfile.mkdtemp()
with open(os.path.join(tmp, 'adv2_mod.py'), 'w') as fh:
    fh.write('def f(x=(1,), y=(1, 2), *, k=(2,)):\n    pass\n')
sys.path.insert(0, tmp)
sys.dont_write_bytecode = True
mod = importlib.import_module('adv2_mod')

from sphinx.ext.autodoc.preserve_defaults import update_defvalue

app = types.SimpleNamespace(config=types.SimpleNamespace(autodoc_preserve_defaults=True))

def run():
    update_defvalue(app, mod.f, False)
    return {n: str(p.default) for n, p in mod.f.__signature__.parameters.items()}

res = {}
def do():
    res.update(run())
    return True

case('update', do)
case('positional_default', lambda: res['x'])
case('multi_default', lambda: res['y'])
case('kwonly_default', lambda: res['k'])
