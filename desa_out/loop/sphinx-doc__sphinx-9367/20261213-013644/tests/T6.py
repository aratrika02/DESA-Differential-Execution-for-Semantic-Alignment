from desa_obs import case, observe
from ast import literal_eval
from sphinx.pycode import ast
from sphinx.util.inspect import signature_from_ast

def read_default():
    source = 'def g(x=(1,)): pass'
    signature = str(signature_from_ast(ast.parse(source).body[0], source))
    observe('signature', signature)
    default = ast.parse('def g' + signature + ': pass').body[0].args.defaults[0]
    value = literal_eval(default)
    return {'type': type(value).__name__, 'value': list(value) if isinstance(value, tuple) else value}

case('rendered_default', lambda: read_default())
