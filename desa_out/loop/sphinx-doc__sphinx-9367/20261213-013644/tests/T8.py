from desa_obs import case, observe
from sphinx.pycode import ast

def render(source):
    return ast.unparse(ast.parse(source).body[0].value, source)

case('single_element_list', lambda: render('[1,]'))
case('single_element_set', lambda: render('{1,}'))
