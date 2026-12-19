from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from docutils import nodes
from sphinx.application import Sphinx

EXT = ("def replace(app, docname, source):\n"
       "    source[0] = source[0].replace('&REPLACE_ME;', 'REPLACED')\n\n"
       "def setup(app):\n"
       "    app.connect('source-read', replace)\n"
       "    return dict(version='1.0', parallel_read_safe=True, parallel_write_safe=True)\n")


def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        (src / 'conf.py').write_text("import os, sys\nsys.path.insert(0, os.path.abspath('.'))\nextensions = ['par_ext']\n", encoding='utf-8')
        (src / 'par_ext.py').write_text(EXT, encoding='utf-8')
        names = ['page%d' % i for i in range(6)]
        (src / 'index.rst').write_text('Index\n=====\n\n.. toctree::\n\n' + ''.join('   %s\n' % n for n in names), encoding='utf-8')
        for n in names:
            (src / (n + '.rst')).write_text('Title\n=====\n\n.. include:: piece.inc\n', encoding='utf-8')
        (src / 'piece.inc').write_text('&REPLACE_ME;\n', encoding='utf-8')
        app = Sphinx(srcdir=str(src), confdir=str(src), outdir=str(root / 'build'),
                     doctreedir=str(root / 'doctrees'), buildername='html',
                     status=None, warning=None, freshenv=True, parallel=2)
        app.build()
        leftover = 0
        replaced = 0
        for n in names:
            tree = app.env.get_doctree(n)
            leftover += tree.astext().count('REPLACE_ME')
            replaced += len([p for p in tree.findall(nodes.paragraph) if p.astext().strip() == 'REPLACED'])
        observe('leftover_markers', leftover)
        observe('replaced_paragraphs', replaced)
        observe('doc_count', len(app.env.all_docs))


case('parallel_read_include', lambda: run())
