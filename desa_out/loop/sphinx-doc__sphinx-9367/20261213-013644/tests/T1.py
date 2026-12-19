from desa_obs import case, observe
from sphinx.pycode import ast

source = '(1,)'
case('singleton', lambda: ast.unparse(ast.parse(source).body[0].value, source))
