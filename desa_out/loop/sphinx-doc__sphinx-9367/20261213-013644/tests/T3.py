from desa_obs import case, observe
from ast import dump
from sphinx.pycode import ast

def round_trip():
    source = '((1,), 2)'
    original = ast.parse(source).body[0].value
    rendered = ast.unparse(original, source)
    observe('rendered', rendered)
    return dump(ast.parse(rendered).body[0].value) == dump(original)

case('nested_tuple_round_trip', lambda: round_trip())
