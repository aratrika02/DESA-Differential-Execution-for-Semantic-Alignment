from desa_obs import case, observe
from sphinx.pycode import ast

def render(source):
    return ast.unparse(ast.parse(source).body[0].value, source)

case('empty_tuple', lambda: render('()'))
case('three_element_tuple', lambda: render('(1, 2, 3)'))
