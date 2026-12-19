from desa_obs import case, observe
import os
import tempfile
from sphinx.config import Config
from sphinx.directives.code import LiteralIncludeReader

CFG = Config({}, {})
TEXT = '    def baz():\n        pass\n\nother\n'

def run(options):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'ex.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(TEXT)
        reader = LiteralIncludeReader(path, options, CFG)
        content, n = reader.read()
        return content

def explicit():
    observe('explicit_dedent', run({'lines': '1-2', 'prepend': 'class Foo:', 'append': '# end', 'dedent': 4}))

def auto():
    observe('auto_dedent', run({'lines': '1-2', 'prepend': 'class Foo:', 'append': '# end', 'dedent': None}))

def indented():
    observe('indented_prepend', run({'lines': '1-2', 'prepend': '      <plugin>', 'dedent': 4}))

def nodedent():
    observe('no_dedent', run({'lines': '1-2', 'prepend': '      <plugin>', 'append': '  </plugin>'}))

case('explicit', explicit)
case('auto', auto)
case('indented', indented)
case('nodedent', nodedent)
