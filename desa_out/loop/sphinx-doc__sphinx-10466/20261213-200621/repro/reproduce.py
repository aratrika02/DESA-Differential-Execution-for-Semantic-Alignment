"""Reproduce: Message.locations duplicated unnecessarily in gettext .pot output.

Builds a tiny Sphinx project where the same message text ("Type") occurs
several times at the same source location:

* a toctree in index.rst with two entries both titled "Type"
* a toctree in doc1.rst with two entries both titled "Type" (toctree entries
  are reported with line 0, like the ``hair.rst:0`` lines in the issue)
* a simple table whose cells all read "Type"

Then it inspects every generated .pot file for duplicated ``#:`` location
lines, which is what the issue reports.
"""
import os
import re
import shutil
import tempfile

# Make the POT-Creation-Date deterministic (read at import time by
# sphinx.builders.gettext).
os.environ['SOURCE_DATE_EPOCH'] = '0'

from sphinx.application import Sphinx  # noqa: E402

tmpdir = tempfile.mkdtemp(prefix='sphinx-gettext-dup-')
srcdir = os.path.join(tmpdir, 'src')
outdir = os.path.join(tmpdir, 'out')
doctreedir = os.path.join(tmpdir, 'doctrees')
os.makedirs(srcdir)

with open(os.path.join(srcdir, 'conf.py'), 'w', encoding='utf-8') as f:
    f.write("project = 'dup'\nmaster_doc = 'index'\n")

with open(os.path.join(srcdir, 'index.rst'), 'w', encoding='utf-8') as f:
    f.write(
        "Index\n"
        "=====\n"
        "\n"
        ".. toctree::\n"
        "\n"
        "   Type <doc1>\n"
        "   Type <doc2>\n"
        "\n"
        "=====  =====\n"
        "Type   Type\n"
        "=====  =====\n"
        "Type   Type\n"
        "=====  =====\n"
    )

with open(os.path.join(srcdir, 'doc1.rst'), 'w', encoding='utf-8') as f:
    f.write(
        "Doc1\n"
        "====\n"
        "\n"
        ".. toctree::\n"
        "\n"
        "   Type <doc3>\n"
        "   Type <doc4>\n"
    )

for name in ('doc2', 'doc3', 'doc4'):
    with open(os.path.join(srcdir, name + '.rst'), 'w', encoding='utf-8') as f:
        f.write("%s\n%s\n\nSome text.\n" % (name, '=' * len(name)))

app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'gettext',
             status=None, warning=None, freshenv=True)
app.build()

pot_names = sorted(n for n in os.listdir(outdir) if n.endswith('.pot'))
duplicated = []
for pot_name in pot_names:
    with open(os.path.join(outdir, pot_name), encoding='utf-8') as f:
        pot = f.read()
    print('--- generated %s ---' % pot_name)
    print(pot)
    print('--- end of %s ---' % pot_name)

    # Collect the location lines belonging to each msgid block.
    for block in re.split(r'\n\n', pot):
        lines = block.splitlines()
        locations = [ln for ln in lines if ln.startswith('#:')]
        if len(locations) != len(set(locations)):
            msgid = [ln for ln in lines if ln.startswith('msgid')]
            duplicated.append((pot_name, msgid, locations))

if duplicated:
    for pot_name, msgid, locations in duplicated:
        print('DUPLICATED LOCATIONS in %s for %s:' % (pot_name, msgid))
        for ln in locations:
            print('   ' + ln)
    print('BUG_REPRODUCED')
else:
    print('no duplicated location lines found')
    print('BUG_NOT_REPRODUCED')

shutil.rmtree(tmpdir, ignore_errors=True)
