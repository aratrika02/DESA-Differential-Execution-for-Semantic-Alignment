from desa_obs import case, observe
from ast import dump
from sphinx.pycode import ast

def rt(source):
    original = ast.parse(source).body[0].value
    rendered = ast.unparse(original, source)
    return dump(ast.parse(rendered).body[0].value) == dump(original)

case('unary_in_singleton', lambda: rt('(-1,)'))
case('list_in_singleton', lambda: rt('([1],)'))
case('set_in_singleton', lambda: rt('({1},)'))
case('nested_singleton', lambda: rt('((1,),)'))
